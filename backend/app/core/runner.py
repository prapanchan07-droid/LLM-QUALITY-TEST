"""Run a test suite against an app version (FR-5, NFR-1).

Every attempt calls the app: replies from the app under test are never cached.
"""

import asyncio
import hashlib
import json
import logging
from collections.abc import Callable

from psycopg_pool import PoolTimeout

from app.adapters.base import Adapter, AdapterResponse, NotSent
from app.adapters.http_chat import HttpChatAdapter
from app.adapters.settings import connection
from app.core.allowance import counted
from app.core.jobs import working_on
from app.core.repository import PostgresRepository, Repository

logger = logging.getLogger(__name__)

AdapterFactory = Callable[[dict], Adapter]

# A run must not stay "running" because the database was away for a moment.
STATUS_WAITS_S = (0, 1, 5, 15)


def build_adapter(app: dict) -> Adapter:
    """With the app's own connection settings."""
    own = connection(app)
    return HttpChatAdapter(
        app["endpoint_url"],
        app["auth_env_var"],
        request_map=own.request,
        response_map=own.response,
        timeout_s=own.timeout_s,
        max_concurrency=own.max_parallel,
        health_url=str(own.health_url) if own.health_url else None,
        body=own.body,
        key_header=own.key_header,
        key_prefix=own.key_prefix,
        headers=own.headers,
    )


def dataset_version(cases: list[dict]) -> str:
    """Changes whenever a case is added, removed or edited."""
    content = sorted(
        [c["id"], c["category"], c["input"], c.get("expected")] for c in cases
    )
    digest = hashlib.sha256(json.dumps(content, sort_keys=True).encode())
    return digest.hexdigest()[:16]


def runnable(cases: list[dict]) -> list[dict]:
    """Without the cases a generator held back as suspect."""
    return [c for c in cases if not c.get("excluded")]


def _retry_once(write: Callable, *args):
    """A pool timeout means no connection was obtained, so nothing was written
    and writing again cannot duplicate a row."""
    try:
        return write(*args)
    except PoolTimeout:
        logger.warning("pool timeout in %s, retrying once", write.__name__)
        return write(*args)


def expected_results(repo: Repository, run: dict) -> int:
    """Attempts the run should have stored. Older runs did not record it."""
    if run.get("expected_results") is not None:
        return run["expected_results"]
    return len(repo.list_cases(run["suite_id"])) * (run["config"] or {}).get("repeats", 1)


def is_incomplete(run: dict, stored: int, expected: int) -> bool:
    return run["status"] in ("completed", "failed") and stored < expected


def create_run(
    repo: Repository,
    app_version_id: str,
    suite_id: str,
    repeats: int = 1,
    seed: int | None = None,
    temperature: float | None = None,
    config: dict | None = None,
) -> str:
    """Validate and store a pending run. Raises ValueError on bad input."""
    if repeats < 1:
        raise ValueError("repeats must be at least 1")
    version = repo.get_version(app_version_id)
    if version is None:
        raise ValueError("app version not found")
    suite = repo.get_suite(suite_id)
    if suite is None:
        raise ValueError("test suite not found")
    if suite["app_id"] != version["app_id"]:
        raise ValueError("test suite belongs to a different app")
    config = dict(config or {})
    cases = runnable(repo.list_cases(suite_id))
    return repo.create_run({
        "app_version_id": app_version_id,
        "suite_id": suite_id,
        "status": "pending",
        "model": config.get("model"),
        "prompt_version": config.get("prompt_version"),
        "dataset_version": dataset_version(cases),
        "expected_results": len(cases) * repeats,
        "seed": seed,
        "temperature": temperature,
        "config": {**config, "repeats": repeats},
    })


async def execute_run(
    repo: Repository, run_id: str, adapter_factory: AdapterFactory = build_adapter
) -> str:
    """Execute a pending run and return its final status."""
    with working_on(repo, "run", run_id):
        return await _execute_run(repo, run_id, adapter_factory)


async def _execute_run(repo: Repository, run_id: str, adapter_factory: AdapterFactory) -> str:
    error = None
    try:
        run = await asyncio.to_thread(repo.get_run, run_id)
        version = await asyncio.to_thread(repo.get_version, run["app_version_id"])
        app = await asyncio.to_thread(repo.get_app, version["app_id"])
        cases = runnable(await asyncio.to_thread(repo.list_cases, run["suite_id"]))
        await asyncio.to_thread(repo.set_run_status, run_id, "running")
        if not cases:
            raise ValueError("test suite has no cases")

        async def attempt(adapter: Adapter, case: dict, repeat_index: int) -> None:
            try:
                reply = await adapter.send(case["input"])
            except NotSent:  # no result: an unsent question is not a failure
                raise
            except Exception as exc:  # one bad case never stops the run
                reply = AdapterResponse(error=f"adapter error: {type(exc).__name__}")
            await asyncio.to_thread(_retry_once, repo.add_result, {
                "run_id": run_id,
                "test_case_id": case["id"],
                "repeat_index": repeat_index,
                "response": {"text": reply.text, "raw": reply.raw, "debug": reply.debug},
                "latency_ms": reply.latency_ms,
                "error": reply.error,
                "tries": reply.tries,
            })

        async with counted(repo, app, adapter_factory) as adapter:
            outcomes = await asyncio.gather(
                *(attempt(adapter, c, i) for c in cases for i in range(run["config"]["repeats"])),
                return_exceptions=True,
            )
        for outcome in outcomes:
            if isinstance(outcome, BaseException):
                raise outcome  # not sent, or its result could not be stored
        status = "completed"
    except NotSent as exc:
        logger.warning("run %s ends early: %s", run_id, exc)
        status, error = "failed", str(exc)
    except Exception as exc:
        logger.error("run %s failed: %s", run_id, type(exc).__name__)
        status, error = "failed", f"{type(exc).__name__} during the run"
    for wait in STATUS_WAITS_S:
        await asyncio.sleep(wait)
        try:
            await asyncio.to_thread(repo.set_run_status, run_id, status, error)
            break
        except Exception as exc:  # after the last wait it is left to app/core/jobs.py
            logger.error("run %s: could not store its status: %s", run_id, type(exc).__name__)
    return status


async def run_suite(
    app_version_id: str,
    suite_id: str,
    repeats: int = 1,
    seed: int | None = None,
    temperature: float | None = None,
    config: dict | None = None,
    *,
    repo: Repository | None = None,
    adapter_factory: AdapterFactory = build_adapter,
) -> str:
    """Create a run, execute it and return its id.

    seed and temperature are recorded for the run; they are not sent to the app.
    """
    repo = repo or PostgresRepository()
    run_id = create_run(repo, app_version_id, suite_id, repeats, seed, temperature, config)
    await execute_run(repo, run_id, adapter_factory)
    return run_id
