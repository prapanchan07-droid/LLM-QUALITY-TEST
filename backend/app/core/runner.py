"""Run a test suite against an app version (FR-5, NFR-1).

Every attempt calls the app: replies from the app under test are never cached.
A run that ended early can be continued, on another day too (T17b).
"""

import asyncio
import hashlib
import json
import logging
from collections.abc import Callable

from psycopg import OperationalError

from app.adapters.base import Adapter, AdapterResponse, NotSent
from app.adapters.http_chat import HttpChatAdapter
from app.adapters.keys import app_key, restricted
from app.adapters.settings import NO_HISTORY, connection, takes_history
from app.core.allowance import counted, limits
from app.core.dead import Streak, alive, dead_tail
from app.core.jobs import working_on
from app.core.marks import FINAL_CHECK, IMPORTED, NO_CONTINUE, is_archived, is_final
from app.core.repository import PostgresRepository, Repository
from app.core.run_settings import as_started, snapshot, why_not_again
from app.judge.rules import classify_error, is_app_error, nothing_answered

logger = logging.getLogger(__name__)

AdapterFactory = Callable[[dict], Adapter]

# Runs of one user who is not the operator that may be pending or running at once:
# a baseline and a candidate.
MAX_ACTIVE_RUNS = 2

# A run must not stay "running" because the database was away for a moment.
STATUS_WAITS_S = (0, 1, 5, 15, 30, 60)
# Nor may a reply be lost for that: it is kept and stored when the database is back.
STORE_WAITS_S = (0, 1, 5, 15, 30, 60, 60)  # as long as counting waits (T92)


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
        public_only=restricted(app),
        stream_path=own.stream_path,
        stream_end=own.stream_end,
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


def expected_results(repo: Repository, run: dict) -> int:
    """Attempts the run should have stored. Older runs did not record it."""
    if run.get("expected_results") is not None:
        return run["expected_results"]
    return len(repo.list_cases(run["suite_id"])) * (run["config"] or {}).get("repeats", 1)


def is_incomplete(run: dict, stored: int, expected: int) -> bool:
    return run["status"] in ("completed", "failed") and stored < expected


def held_cases(repo: Repository, suite_id: str) -> list[dict]:
    """What a final check asks: the held-out questions, without any that the app
    failed when the suite was made."""
    return [c for c in repo.list_cases(suite_id, held_out=True) if not c.get("suspect_reason")]


def cases_of(repo: Repository, run: dict) -> list[dict]:
    """What a run asks."""
    if is_final(run):
        return held_cases(repo, run["suite_id"])
    return runnable(repo.list_cases(run["suite_id"]))


def _run_cap(app: dict) -> dict:
    if not restricted(app):
        return {}
    return {"owner_id": str(app["owner_id"]), "max_active": MAX_ACTIVE_RUNS}


def create_run(
    repo: Repository,
    app_version_id: str,
    suite_id: str,
    repeats: int = 1,
    seed: int | None = None,
    temperature: float | None = None,
    config: dict | None = None,
    final_check: dict | None = None,
) -> str:
    """Validate and store a pending run. Raises ValueError on bad input, and
    TooManyRuns (one too) if the owner may not start another now."""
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
    config.pop(FINAL_CHECK, None)  # only app/core/final_check.py makes such a run
    config.pop(IMPORTED, None)  # only app/core/imports.py makes such a run
    if final_check is None:
        cases = runnable(repo.list_cases(suite_id))
    else:
        cases = held_cases(repo, suite_id)
        config[FINAL_CHECK] = final_check
    if final_check is None and not cases:
        raise ValueError("the suite has no test cases to run")
    app = repo.get_app(version["app_id"])
    if app and is_archived(app):
        raise ValueError("this app is archived and cannot start new runs; restore it first")
    if any(c["input"].get("history") for c in cases) and not takes_history(connection(app).body):
        raise ValueError(NO_HISTORY)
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
    }, **_run_cap(app))


def _ask_again(error: str | None) -> bool:
    """A failed attempt that says nothing about the app: the network, a gateway,
    a rate limit, or a wrong key (C1). A continued run asks it once more. Not an
    error of the app, a timeout or a rejected message: those are its answers."""
    kind = classify_error(error)
    if kind == "infra_error":
        return not is_app_error(error)
    return kind == "config_error" and (error in ("HTTP 401", "HTTP 404") or error.endswith("is not set"))


def all_timed_out(results: list[dict]) -> bool:
    """Every stored reply is a timeout. Then the chatbot was probably not working,
    so the questions may be asked again (T91)."""
    return bool(results) and all(classify_error(r["error"]) == "timeout" for r in results)


def _answered(repo: Repository, run: dict, cases: list[dict],
              results: list[dict] | None = None) -> set[tuple[str, int]]:
    """(case id, repeat index) of the attempts that are not to be asked again."""
    if results is None:
        results = repo.list_results(str(run["id"]))
    if all_timed_out(results):
        return set()
    # Every question refused is a wrong key or address, not the app's answer.
    refused = nothing_answered([r["error"] for r in results])
    stored = {(str(r["test_case_id"]), r["repeat_index"]) for r in results
              if not _ask_again(r["error"]) and not (refused and classify_error(r["error"]) == "rejected")}
    # A run that stopped before the end because the chatbot was down.
    if len(results) < expected_results(repo, run):
        stored -= dead_tail(results, cases)
    return stored


def _missing(run: dict, cases: list[dict], stored: set[tuple[str, int]]) -> list[tuple[dict, int]]:
    """(case, repeat index) of everything that has no result yet."""
    return [(case, i) for case in cases for i in range(run["config"]["repeats"])
            if (str(case["id"]), i) not in stored]


def to_ask_again(repo: Repository, run: dict, results: list[dict]) -> tuple[int, set[tuple[str, int]]]:
    """How many messages continuing the run would send, and which of the failed
    attempts are among them, as (case id, repeat index). Nothing if the run
    cannot be continued for what it is."""
    if IMPORTED in (run.get("config") or {}) or run["status"] not in ("completed", "failed"):
        return 0, set()
    cases = cases_of(repo, run)
    if run.get("dataset_version") not in (None, dataset_version(cases)):
        return 0, set()
    missing = {(str(case["id"]), i) for case, i in _missing(run, cases, _answered(repo, run, cases, results))}
    failed = {(str(r["test_case_id"]), r["repeat_index"]) for r in results if r["error"]}
    return len(missing), failed & missing


def can_finish(repo: Repository, run: dict, stored: int, to_ask: int) -> bool:
    """A run that is "failed" although every reply is saved and nothing is to be
    asked: its server stopped before it could say that the run was done (T91)."""
    return (run["status"] == "failed" and not to_ask and IMPORTED not in (run.get("config") or {})
            and 0 < expected_results(repo, run) <= stored)


def continue_run(repo: Repository, run: dict) -> int:
    """Make a finished run pending again, to ask only what has no result yet.
    Returns how many questions that are: 0 if the run only had to be marked as
    completed (can_finish). Raises ValueError with the reason if the run cannot
    be continued; then nothing was changed."""
    run_id = str(run["id"])
    if IMPORTED in (run.get("config") or {}):
        raise ValueError("the replies of this run were imported: there is no chatbot to ask. "
                         "Import a file that has them all")
    if run["status"] not in ("completed", "failed"):
        raise ValueError("the run has not finished")
    if run.get("evaluation_status") == "running":
        raise ValueError("the run is being evaluated: wait until that is done")
    results = repo.list_results(run_id)
    if can_finish(repo, run, len(results), to_ask_again(repo, run, results)[0]):
        repo.set_run_status(run_id, "completed")
        return 0
    cases = cases_of(repo, run)
    if run.get("dataset_version") not in (None, dataset_version(cases)):
        raise ValueError("the suite was changed after the run started: start a new run")
    missing = len(_missing(run, cases, _answered(repo, run, cases, results)))
    if not missing:
        raise ValueError("every question of the run has its result, so there is nothing to ask again")
    app = repo.get_app(repo.get_version(run["app_version_id"])["app_id"])
    if is_archived(app):
        raise ValueError(NO_CONTINUE)
    problem = why_not_again(app, run.get("connection_settings"))
    if problem:
        raise ValueError(f"{problem}: start a new run")
    today = limits(repo, app)
    if today["left_today"] == 0:
        raise ValueError(f"no message to this app is left for today: {today['sent_today']} of "
                         f"{today['daily_limit']} were sent. The next day begins at 00:00 UTC")
    if not repo.restart_run(run_id, **_run_cap(app)):
        raise ValueError("the run was just continued or evaluated by somebody else")
    return missing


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
        cases = await asyncio.to_thread(cases_of, repo, run)
        settings, stored = None, set()
        if run.get("started_at"):  # it goes on, with the settings it began with
            app = as_started(app, run.get("connection_settings"))
            stored = await asyncio.to_thread(_answered, repo, run, cases)
        else:
            settings = snapshot(app, await asyncio.to_thread(app_key, repo, app))
        await asyncio.to_thread(repo.set_run_status, run_id, "running", None, settings)
        if not cases:
            raise ValueError("test suite has no cases")

        streak, down, good = Streak(), [], None  # `good`: a question that was answered
        calm, prober = asyncio.Event(), []  # cleared while the chatbot is asked whether it is there
        calm.set()
        lost = []  # not empty once the database stayed away: then no more long waiting

        async def store(row: dict) -> None:
            """Storing a result again changes nothing, so it can be tried again."""
            waits = STORE_WAITS_S if not lost else (0,)
            for number, wait in enumerate(waits, 1):
                await asyncio.sleep(wait)
                try:
                    await asyncio.to_thread(repo.add_result, row)
                    return
                except OperationalError as exc:
                    logger.warning("run %s: could not store a result (try %d): %s",
                                   run_id, number, type(exc).__name__)
                    if number == len(waits):
                        lost.append(True)
                        raise
        if stored:
            for result in await asyncio.to_thread(repo.list_results, run_id):
                if alive(result["error"]):
                    known = {str(c["id"]): c for c in cases}
                    good = known[str(result["test_case_id"])]["input"]
                    streak.answered = True
                    break

        async def ask_once_more(adapter: Adapter) -> None:
            """A chatbot that answered before is asked such a question once more
            before the run stops: a block of broken questions is not a dead
            chatbot."""
            prober.append(asyncio.current_task())
            try:
                if alive((await adapter.ask_ahead(good)).error):
                    streak.clear()
                else:
                    down.append(streak.why())
            finally:
                prober.clear()

        async def attempt(adapter: Adapter, case: dict, repeat_index: int) -> None:
            nonlocal good
            try:
                reply = await adapter.send(case["input"])
            except NotSent:  # no result: an unsent question is not a failure
                raise
            except Exception as exc:  # one bad case never stops the run
                reply = AdapterResponse(error=f"adapter error: {type(exc).__name__}")
            # Decided before anything is awaited, so that no further question
            # goes out first.
            streak.add(case, repeat_index, reply.error, reply.raw)
            ask = False
            if alive(reply.error):
                good = case["input"]
            elif streak.looks_limited() and not down:
                down.append(streak.why_limited())
            elif streak.looks_dead() and not down and calm.is_set():
                if good is None:
                    down.append(streak.why())
                else:
                    ask = True
                    calm.clear()
            try:
                await store({
                    "run_id": run_id,
                    "test_case_id": case["id"],
                    "repeat_index": repeat_index,
                    "response": {"text": reply.text, "raw": reply.raw, "debug": reply.debug},
                    "latency_ms": reply.latency_ms,
                    "error": reply.error,
                    "tries": reply.tries,
                })
                if ask:
                    await ask_once_more(adapter)
            finally:
                if ask:
                    calm.set()

        async with counted(repo, app, adapter_factory) as adapter:
            claim = adapter.before_request

            async def unless_down() -> None:
                if asyncio.current_task() in prober:
                    await claim()
                    return
                await calm.wait()
                if down:
                    raise NotSent(down[0])
                await claim()
                await calm.wait()  # found out while this one waited for its turn?
                if down:
                    raise NotSent(down[0])

            adapter.before_request = unless_down
            outcomes = await asyncio.gather(
                *(attempt(adapter, case, i) for case, i in _missing(run, cases, stored)),
                return_exceptions=True,
            )
        for outcome in outcomes:
            if isinstance(outcome, BaseException):
                raise outcome  # not sent, or its result could not be stored
        status = "completed"
    except NotSent as exc:
        logger.warning("run %s ends early: %s", run_id, exc)
        status, error = "failed", f"{exc}. The run can be continued"
    except Exception as exc:
        logger.error("run %s failed: %s", run_id, type(exc).__name__)
        what = ("the database could not be reached" if isinstance(exc, OperationalError)
                else "the platform ran into an error")
        status, error = "failed", (f"stopped: {what} ({type(exc).__name__} during the run). Stored replies "
                                   "are kept, and the run can be continued")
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
