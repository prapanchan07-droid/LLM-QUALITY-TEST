"""Run a test suite against an app version (FR-5, NFR-1).

Every attempt calls the app: replies from the app under test are never cached.
"""

import asyncio
import hashlib
import json
import logging
from collections.abc import Callable

from app.adapters.base import Adapter, AdapterResponse
from app.adapters.http_chat import HttpChatAdapter
from app.core.repository import PostgresRepository, Repository

logger = logging.getLogger(__name__)

AdapterFactory = Callable[[dict], Adapter]


def build_adapter(app: dict) -> Adapter:
    """`apps.profile["http"]` may override the request and response mapping."""
    mapping = (app.get("profile") or {}).get("http") or {}
    return HttpChatAdapter(
        app["endpoint_url"],
        app["auth_env_var"],
        request_map=mapping.get("request"),
        response_map=mapping.get("response"),
    )


def _dataset_version(cases: list[dict]) -> str:
    """Changes whenever a case is added, removed or edited."""
    content = sorted(
        [c["id"], c["category"], c["input"], c.get("expected")] for c in cases
    )
    digest = hashlib.sha256(json.dumps(content, sort_keys=True).encode())
    return digest.hexdigest()[:16]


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
    return repo.create_run({
        "app_version_id": app_version_id,
        "suite_id": suite_id,
        "status": "pending",
        "model": config.get("model"),
        "prompt_version": config.get("prompt_version"),
        "dataset_version": _dataset_version(repo.list_cases(suite_id)),
        "seed": seed,
        "temperature": temperature,
        "config": {**config, "repeats": repeats},
    })


async def execute_run(
    repo: Repository, run_id: str, adapter_factory: AdapterFactory = build_adapter
) -> str:
    """Execute a pending run and return its final status."""
    adapter = None
    try:
        run = await asyncio.to_thread(repo.get_run, run_id)
        version = await asyncio.to_thread(repo.get_version, run["app_version_id"])
        app = await asyncio.to_thread(repo.get_app, version["app_id"])
        cases = await asyncio.to_thread(repo.list_cases, run["suite_id"])
        await asyncio.to_thread(repo.set_run_status, run_id, "running")
        if not cases:
            raise ValueError("test suite has no cases")
        adapter = adapter_factory(app)

        async def attempt(case: dict, repeat_index: int) -> None:
            try:
                reply = await adapter.send(case["input"])
            except Exception as exc:  # one bad case never stops the run
                reply = AdapterResponse(error=f"adapter error: {type(exc).__name__}")
            await asyncio.to_thread(repo.add_result, {
                "run_id": run_id,
                "test_case_id": case["id"],
                "repeat_index": repeat_index,
                "response": {"text": reply.text, "raw": reply.raw, "debug": reply.debug},
                "latency_ms": reply.latency_ms,
                "error": reply.error,
            })

        outcomes = await asyncio.gather(
            *(attempt(c, i) for c in cases for i in range(run["config"]["repeats"])),
            return_exceptions=True,
        )
        for outcome in outcomes:
            if isinstance(outcome, BaseException):
                raise outcome  # a result could not be stored
        status = "completed"
    except Exception as exc:
        logger.error("run %s failed: %s", run_id, type(exc).__name__)
        status = "failed"
    finally:
        if adapter is not None:
            await adapter.aclose()
    await asyncio.to_thread(repo.set_run_status, run_id, status)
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
