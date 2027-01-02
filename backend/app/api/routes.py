"""API for apps, versions, runs, scores, comparisons and the release gate.

Authentication is in app/api/auth.py and covers every route. With sign-in, app/api/access.py
checks every id that a request names; the lists here are limited to the caller's own."""

import asyncio
from typing import Literal
import base64
import binascii
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, SecretStr, field_validator

from app.adapters.base import NotSent
from app.adapters.connection_check import result, try_out
from app.adapters.http_chat import check_auth_env_var, scrub
from app.adapters.keys import NO_MASTER_KEY, app_key, master_key, restricted, seal, variable_key
from app.adapters.public import NotPublic, check_public_url
from app.adapters.settings import NO_HISTORY, changed, connection, takes_history
from app.api.auth import Caller, current_caller
from app.core import evaluator, final_check
from app.core.allowance import COUNT_WAITS_NOW_S, counted, estimate, limits
from app.core.user_limits import daily_messages, max_apps, suite_cap
from app.core.comparator import (
    DEFAULT_CONFIDENCE,
    DEFAULT_MIN_EFFECT,
    ComparisonError,
    compare_runs,
)
from app.core.evaluator import evaluate_in_background, summarize
from app.core.problems import problems, with_detail
from app.core.imports import import_records
from app.core.marks import NO_NEW_SUITE, is_archived, is_final
from app.core.report import ReportError, build_report, result_rows
from app.core.report_export import CONTENT_POLICY, csv_table, html_page
from app.core.repository import NAMES, DuplicateError, PostgresRepository, Repository, TooManyGenerations, TooManyRuns
from app.core.run_settings import without_address
from app.core.runner import (
    AdapterFactory,
    all_timed_out,
    build_adapter,
    can_finish,
    continue_run,
    create_run,
    execute_run,
    expected_results,
    is_incomplete,
    to_ask_again,
)
from app.db import open_pool
from app.generator.build import MAX_SIZE, MIN_SIZE, Options, create_suite_shell, fill_in_background
from app.generator.discovery import MAX_MESSAGES
from app.generator.profile import new_profile
from app.generator.seed import GeneratorError
from app.gate.gate import GateError, evaluate, make_policy
from app.packs.agent import pack_cases
from app.packs.conversation import PACK_NAME as CONVERSATION, pack_cases as conversation_cases
from app.packs.records import MAX_BYTES as MAX_IMPORT_BYTES, read as read_records

router = APIRouter()


def get_repository() -> Repository:
    if open_pool() is None:
        raise HTTPException(503, "DATABASE_URL is not set, or cannot be read: see the server log")
    return PostgresRepository()


def get_adapter_factory() -> AdapterFactory:
    return build_adapter


MAX_DAILY_LIMIT = 1_000_000


class AppIn(BaseModel):
    name: str = Field(min_length=1)
    endpoint_url: HttpUrl
    auth_env_var: str | None = None  # the operator's apps only; others store a key (POST /apps/{id}/key)
    profile: dict = Field(default_factory=dict)
    daily_limit: int | None = Field(None, ge=0, le=MAX_DAILY_LIMIT)

    @field_validator("auth_env_var")
    @classmethod
    def _allowed(cls, value: str | None) -> str | None:
        return value if value is None else check_auth_env_var(value)

    @field_validator("name")
    @classmethod
    def _named(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("it is empty")
        return value.strip()


class VersionIn(BaseModel):
    label: str = Field(min_length=1)
    notes: str | None = None


class RunIn(BaseModel):
    app_version_id: UUID
    suite_id: UUID
    # With one reply per question several release rules cannot work, so 3 (Q6).
    repeats: int = Field(3, ge=1, le=20)
    seed: int | None = Field(None, ge=-(2**63), lt=2**63)
    temperature: float | None = Field(None, ge=0)
    config: dict = Field(default_factory=dict)


NO_VARIABLES = "only the platform's operator can name a key variable of the server"


def _within(daily_limit: int | None) -> None:
    """422 if a user who is not the operator asks for more than all their apps get."""
    if daily_limit is not None and daily_limit > daily_messages():
        raise HTTPException(422, f"daily_limit can be at most {daily_messages()}")


def _public(*urls: object) -> None:
    """422 unless each given address is a public https one (app/adapters/public.py)."""
    for url in urls:
        if url:
            try:
                check_public_url(str(url))
            except NotPublic as exc:
                raise HTTPException(422, str(exc)) from None


def _checked_settings(stored: dict | None, changes: dict, key: str | None) -> dict:
    """The connection settings after a change, or 422 with the reason."""
    if not isinstance(changes, dict):
        raise HTTPException(422, "profile.http must be an object")
    try:
        settings = changed(stored, changes)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    key = key or ""
    if len(key) >= 8 and scrub(settings, key) != settings:
        raise HTTPException(422, "the settings hold the app's key. Take it out: the platform reads the "
                                 "key from the environment and sends it in key_header")
    return settings


@router.post("/apps", status_code=201)
def post_app(body: AppIn, repo: Repository = Depends(get_repository),
             caller: Caller = Depends(current_caller)) -> dict:
    if not caller.operator and body.auth_env_var:
        raise HTTPException(403, NO_VARIABLES)
    if caller.operator and not body.auth_env_var and not master_key():
        raise HTTPException(422, "give a 'Key variable name' (auth_env_var): the name of the server's variable "
                                 "that holds the app's key. It can be left out only when QE_MASTER_KEY is set on "
                                 "the server, so that a key can be stored from here")
    try:
        profile = new_profile(body.profile)
    except GeneratorError as exc:
        raise HTTPException(422, str(exc)) from None
    if profile.get("http"):
        key = variable_key({"auth_env_var": body.auth_env_var})
        profile["http"] = _checked_settings({}, profile["http"], key)
    if not caller.operator:
        _public(body.endpoint_url, (profile.get("http") or {}).get("health_url"))
        _within(body.daily_limit)
    app_id = repo.create_app(
        body.name, str(body.endpoint_url), body.auth_env_var, profile, body.daily_limit,
        owner_id=caller.user_id,
        **({} if caller.operator else {"max_apps": max_apps()}),
    )
    return {"id": app_id}


ARCHIVE_MIGRATION = "archiving apps needs migration 017 (017_archive_apps.sql) to be applied first"


@router.get("/apps")
def get_apps(
    limit: int = Query(200, ge=1, le=200),
    include_archived: bool = Query(False),
    repo: Repository = Depends(get_repository),
    caller: Caller = Depends(current_caller),
) -> list[dict]:
    """Names only: neither the address nor anything about the app's key.
    Archived apps are hidden unless include_archived=true."""
    return repo.list_apps(limit, caller.scope, include_archived=include_archived)


@router.post("/apps/{app_id}/archive")
def post_archive_app(app_id: UUID, repo: Repository = Depends(get_repository)) -> dict:
    """Archive an app without deleting its runs, comparisons or gate results."""
    require_app(repo, app_id)
    updated = repo.set_app_archived(str(app_id), True)
    if updated is False:
        raise HTTPException(503, ARCHIVE_MIGRATION)
    if updated is None:
        raise HTTPException(404, "app not found")
    return updated


@router.post("/apps/{app_id}/restore")
def post_restore_app(app_id: UUID, repo: Repository = Depends(get_repository)) -> dict:
    """Restore a previously archived app."""
    require_app(repo, app_id)
    updated = repo.set_app_archived(str(app_id), False)
    if updated is False:
        raise HTTPException(503, ARCHIVE_MIGRATION)
    if updated is None:
        raise HTTPException(404, "app not found")
    return updated


def require_app(repo: Repository, app_id: UUID) -> dict:
    app = repo.get_app(str(app_id))
    if app is None:
        raise HTTPException(404, "app not found")
    return app


def require_active_app(repo: Repository, app_id: UUID) -> dict:
    """For what makes a new test set: an archived app gets none."""
    app = require_app(repo, app_id)
    if is_archived(app):
        raise HTTPException(409, NO_NEW_SUITE)
    return app


def _connection(repo: Repository, app: dict) -> dict:
    """The settings in full. Never the address, the key or its variable's name."""
    key = app_key(repo, app)
    saved = repo.get_app_key(str(app["id"])) if master_key() else None
    settings = connection(app).model_dump(mode="json", exclude={"health_url"})
    return {**scrub(settings, key or ""), "key_is_set": bool(key),
            "key_saved_at": saved and saved["updated_at"], **limits(repo, app)}


@router.get("/apps/{app_id}/connection")
def get_connection(app_id: UUID, repo: Repository = Depends(get_repository)) -> dict:
    return _connection(repo, require_app(repo, app_id))


class ConnectionIn(BaseModel):
    """What is left out stays as it is. All other fields are connection settings
    (app/adapters/settings.py)."""

    model_config = ConfigDict(extra="allow")

    endpoint_url: HttpUrl | None = None
    auth_env_var: str | None = None
    daily_limit: int | None = Field(None, ge=0, le=MAX_DAILY_LIMIT)

    @field_validator("endpoint_url", "auth_env_var")
    @classmethod
    def _not_empty(cls, value):
        if value is None:
            raise ValueError("it cannot be removed")
        return check_auth_env_var(value) if isinstance(value, str) else value


@router.post("/apps/{app_id}/connection")
def post_connection(
    app_id: UUID, body: ConnectionIn, repo: Repository = Depends(get_repository),
    caller: Caller = Depends(current_caller),
) -> dict:
    app = require_app(repo, app_id)
    if not caller.operator and "auth_env_var" in body.model_fields_set:
        raise HTTPException(403, NO_VARIABLES)
    fields = {name: str(value) if name == "endpoint_url" else value
              for name, value in body.model_dump(include=body.model_fields_set).items()
              if name in ConnectionIn.model_fields}
    if body.model_extra:
        stored = (app.get("profile") or {}).get("http")
        key = app_key(repo, {**app, "auth_env_var": fields.get("auth_env_var", app["auth_env_var"])})
        fields["profile"] = {"http": _checked_settings(stored, body.model_extra, key)}
    if restricted(app):  # only what changes: a saved address is checked at every request anyway
        new = (body.model_extra or {}).get("health_url")
        _public(fields.get("endpoint_url"), new)
        _within(fields.get("daily_limit"))
    if fields:
        repo.update_app(str(app_id), fields)
    return _connection(repo, {**app, **fields})


class KeyIn(BaseModel):
    """SecretStr: it cannot end up in a log or an error message by accident."""

    key: SecretStr

    @field_validator("key")
    @classmethod
    def _sendable(cls, value: SecretStr) -> SecretStr:
        text = value.get_secret_value().strip()
        if not (8 <= len(text) <= 500 and text.isascii() and text.isprintable()):
            raise ValueError("a key has 8 to 500 plain characters")  # never say what was given
        return SecretStr(text)


@router.post("/apps/{app_id}/key")
def post_key(app_id: UUID, body: KeyIn, repo: Repository = Depends(get_repository)) -> dict:
    """Store the key of an app, encrypted, in place of the one before. No route returns it."""
    app = require_app(repo, app_id)
    if not master_key():
        raise HTTPException(409, NO_MASTER_KEY)
    key = body.key.get_secret_value()
    stored = (app.get("profile") or {}).get("http") or {}
    if scrub(stored, key) != stored:
        raise HTTPException(422, "the connection settings hold this key. Take it out of them first")
    repo.set_app_key(str(app_id), *seal(str(app_id), key))
    return _connection(repo, app)


@router.post("/apps/{app_id}/key/delete")
def post_key_delete(app_id: UUID, repo: Repository = Depends(get_repository)) -> dict:
    app = require_app(repo, app_id)
    if not master_key():
        raise HTTPException(409, NO_MASTER_KEY)
    repo.delete_app_key(str(app_id))
    return _connection(repo, app)


class MessageIn(BaseModel):
    message: str = Field("Hello", min_length=1, max_length=2000)
    language: str = Field("en", max_length=20)


@router.post("/apps/{app_id}/connection/test")
async def post_connection_test(
    app_id: UUID,
    body: MessageIn | None = None,
    repo: Repository = Depends(get_repository),
    factory: AdapterFactory = Depends(get_adapter_factory),
) -> dict:
    """Send one message. It can take as long as the app's time limit."""
    app = await asyncio.to_thread(require_app, repo, app_id)
    try:
        async with counted(repo, app, factory, waits=COUNT_WAITS_NOW_S) as adapter:
            return await try_out(adapter, (body or MessageIn()).model_dump())
    except NotSent as exc:
        return result("limit_reached", f"Nothing was sent: {exc}.")


@router.get("/estimate")
def get_estimate(
    app_id: UUID | None = None,
    size: int = Query(240, ge=MIN_SIZE, le=MAX_SIZE),
    discovery: bool = False,
    suite_id: UUID | None = None,
    repeats: int = Query(3, ge=1, le=20),
    repo: Repository = Depends(get_repository),
) -> dict:
    """Messages that making a suite (`app_id`, `size`), asking the app what it knows
    (`app_id`, `discovery`) or a run (`suite_id`, `repeats`) would send at most,
    without retries. Sends nothing."""
    if (app_id is None) == (suite_id is None) or (discovery and suite_id):
        raise HTTPException(422, "give app_id and size for a new suite, app_id and discovery=true for a draft "
                                 "of the profile without a document, or suite_id and repeats for a run")
    if app_id:
        return estimate(repo, require_app(repo, app_id), MAX_MESSAGES if discovery else size)
    suite = repo.get_suite(str(suite_id))
    if suite is None:
        raise HTTPException(404, "suite not found")
    cases, _ = repo.page_cases(str(suite_id), excluded=False, limit=1, offset=0)
    return estimate(repo, repo.get_app(suite["app_id"]), cases * repeats)


@router.get("/apps/{app_id}/versions")
def get_versions(app_id: UUID, repo: Repository = Depends(get_repository)) -> list[dict]:
    require_app(repo, app_id)
    return repo.list_versions(str(app_id))


@router.get("/apps/{app_id}/suites")
def get_suites(app_id: UUID, repo: Repository = Depends(get_repository)) -> list[dict]:
    require_app(repo, app_id)
    return [
        {
            "id": s["id"], "name": s["name"], "created_at": s["created_at"],
            "cases": {"included": s["included"], "excluded": s["excluded"],
                      **({"held_out": s["held_out"]} if s.get("held_out") else {})},
            "generation_status": s["generation_status"],
        }
        for s in repo.list_suites(str(app_id))
    ]


# About a question that the app failed when its suite was made.
SUSPECT_FIELDS = ("excluded", "suspect_reason", "suspect_reply", "suspect_part", "question_wrong")


@router.get("/suites/{suite_id}/cases")
def get_cases(
    suite_id: UUID,
    excluded: bool | None = None,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0, le=1_000_000),
    repo: Repository = Depends(get_repository),
) -> dict:
    total, rows = repo.page_cases(str(suite_id), excluded, limit, offset)
    if not total and repo.get_suite(str(suite_id)) is None:
        raise HTTPException(404, "suite not found")
    return {
        "total": total, "limit": limit, "offset": offset,
        "cases": [
            {
                "id": c["id"], "category": c["category"], "group": c["group_key"],
                "input": c["input"], "expected": c["expected"],
                **{name: c[name] for name in SUSPECT_FIELDS},
            }
            for c in rows
        ],
    }


class QuestionIn(BaseModel):
    question_wrong: bool


@router.post("/suites/{suite_id}/cases/{case_id}/question")
def post_question(
    suite_id: UUID, case_id: UUID, body: QuestionIn, repo: Repository = Depends(get_repository)
) -> dict:
    """The owner says whether a held-back question is itself wrong. Then it does
    not count in the quality report."""
    case = repo.set_question_wrong(str(suite_id), str(case_id), body.question_wrong)
    if case is None:
        raise HTTPException(404, "this suite has no held-back question with that id")
    return {"id": case["id"], **{name: case[name] for name in SUSPECT_FIELDS}}


@router.post("/apps/{app_id}/versions", status_code=201)
def post_version(
    app_id: UUID, body: VersionIn, repo: Repository = Depends(get_repository)
) -> dict:
    if repo.get_app(str(app_id)) is None:
        raise HTTPException(404, "app not found")
    try:
        return {"id": repo.create_version(str(app_id), body.label, body.notes)}
    except DuplicateError:
        raise HTTPException(409, "this app already has a version with that label") from None


@router.post("/runs", status_code=202)
def post_run(
    body: RunIn,
    background: BackgroundTasks,
    repo: Repository = Depends(get_repository),
    factory: AdapterFactory = Depends(get_adapter_factory),
) -> dict:
    try:
        run_id = create_run(
            repo, str(body.app_version_id), str(body.suite_id),
            body.repeats, body.seed, body.temperature, body.config,
        )
    except TooManyRuns as exc:
        raise HTTPException(429, str(exc)) from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    background.add_task(execute_run, repo, run_id, factory)
    return {"id": run_id, "status": "pending"}


def _require_run(repo: Repository, run_id: UUID) -> dict:
    """Not the run of a final check: its results hold the held-out questions."""
    run = repo.get_run(str(run_id))
    if run is None or is_final(run):
        raise HTTPException(404, "run not found")
    return run


LIST_FIELDS = ("id", "status", "error", "app_version_id", "suite_id", "model", "created_at",
               "app_name", "version_label", "suite_name")


def _counted(counts: dict) -> dict:
    return {"counts": {name: counts[name] for name in ("results", "errors")},
            "reply_days": counts["days"]}


@router.get("/runs")
def get_runs(
    limit: int = Query(50, ge=1, le=200), repo: Repository = Depends(get_repository),
    caller: Caller = Depends(current_caller),
) -> list[dict]:
    runs = repo.list_runs(limit=limit, scope=caller.scope)
    counts = repo.count_results([r["id"] for r in runs])
    return [{**{f: r[f] for f in LIST_FIELDS}, **_counted(counts[r["id"]])} for r in runs]


@router.get("/runs/{run_id}")
def get_run(run_id: UUID, repo: Repository = Depends(get_repository)) -> dict:
    run = _require_run(repo, run_id)
    counts = repo.count_results([str(run_id)])[str(run_id)]
    expected = expected_results(repo, run)
    incomplete = is_incomplete(run, counts["results"], expected)
    # Why replies failed, and what continuing would send. Read only if there is something to tell.
    results = repo.list_results(str(run_id)) if counts["errors"] or incomplete else []
    to_ask, again = to_ask_again(repo, run, results) if results or incomplete else (0, set())
    return {
        **run,
        "connection_settings": without_address(run.get("connection_settings")),
        **_counted(counts),
        "expected_results": expected,
        "incomplete": incomplete,
        "to_ask": to_ask,
        "to_retry": len(again),
        "all_timed_out": all_timed_out(results),
        "can_finish": can_finish(repo, run, counts["results"], to_ask),
        "problems": problems(results, again),
    }


@router.post("/runs/{run_id}/continue", status_code=202)
def post_continue(
    run_id: UUID,
    background: BackgroundTasks,
    repo: Repository = Depends(get_repository),
    factory: AdapterFactory = Depends(get_adapter_factory),
) -> dict:
    """Send only the questions that have no result yet. A run with all of them
    saved that is still "failed" is marked as completed, and nothing is sent."""
    try:
        missing = continue_run(repo, _require_run(repo, run_id))
    except TooManyRuns as exc:
        raise HTTPException(429, str(exc)) from None
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None
    if not missing:
        return {"id": str(run_id), "status": "completed", "missing": 0}
    background.add_task(execute_run, repo, str(run_id), factory)
    return {"id": str(run_id), "status": "pending", "missing": missing}


@router.get("/runs/{run_id}/results")
def get_results(run_id: UUID, repo: Repository = Depends(get_repository)) -> list[dict]:
    _require_run(repo, run_id)
    return with_detail(repo.list_results(str(run_id)))


JUDGE_CONSENT = (
    "the judge sends the app's replies to a free-tier LLM provider that may keep them. Set allow_external_llm to "
    "accept that, and only for synthetic or public texts: never for personal or internal ones")

CLAUDE_CONSENT = (
    "this judge sends the app's replies to Claude, made by Anthropic, a paid service. Set allow_external_llm "
    "and allow_claude to accept that, and only for synthetic or public texts: never for personal or internal ones")
CLAUDE_OFF = "the Claude judge is off: add QE_ANTHROPIC_KEY to .env and restart the API"


@router.post("/runs/{run_id}/evaluate", status_code=202)
def post_evaluate(
    run_id: UUID,
    background: BackgroundTasks,
    judge: bool = False,
    allow_external_llm: bool = False,
    judge_by: Literal["gemini", "claude"] = "gemini",
    allow_claude: bool = False,
    repo: Repository = Depends(get_repository),
) -> dict:
    claude = judge and judge_by == "claude"
    if claude and not (allow_external_llm and allow_claude):
        raise HTTPException(422, CLAUDE_CONSENT)
    if judge and not allow_external_llm:
        raise HTTPException(422, JUDGE_CONSENT)
    run = _require_run(repo, run_id)
    if run["status"] not in ("completed", "failed"):
        raise HTTPException(409, "run has not finished")
    # A second press would ask the judge again, on the same quota. A server that
    # stopped mid-way does not leave this behind (app/core/jobs.py).
    if run.get("evaluation_status") == "running":
        raise HTTPException(409, "the run is being evaluated: wait until that is done")
    # Checked first: an evaluation without its judge would still replace the scores.
    if claude and not evaluator.get_client().ready("claude"):
        raise HTTPException(409, CLAUDE_OFF)
    # Stored before replying, so the next summary does not show the last outcome.
    # In one step with the check above: of two presses at once, one starts.
    if not repo.start_evaluation(str(run_id)):
        raise HTTPException(409, "the run is being evaluated or was just continued: wait until that is done")
    background.add_task(evaluate_in_background, repo, str(run_id), use_judge=judge,
                        **({"judge_by": "claude"} if claude else {}))
    return {"id": str(run_id), "judge": judge, **({"judge_by": "claude"} if claude else {})}


@router.get("/runs/{run_id}/scores")
def get_scores(run_id: UUID, repo: Repository = Depends(get_repository)) -> list[dict]:
    _require_run(repo, run_id)
    return with_corrections(repo.list_scores(str(run_id)), repo.list_corrections(str(run_id)) or [])


NO_CORRECTIONS = "marking a verdict is not available until migration 016 is applied to the database"


def _of_the_judge(score: dict) -> bool:
    return score.get("judge") not in (None, "rule")  # the rules label their scores "rule"


def _verdict_key(row: dict) -> tuple[str, str]:
    return str(row["result_id"]), row["metric"]


def with_corrections(scores: list[dict], corrections: list[dict]) -> list[dict]:
    """The scores as they are, and beside a verdict that the owner called wrong
    what the owner says. Nothing else reads corrections."""
    marked = {_verdict_key(c): c for c in corrections}
    return [score if (c := marked.get(_verdict_key(score))) is None or not _of_the_judge(score) else
            {**score, "correction": {"passed": not c["judge_passed"], "reason": c["reason"],
                                     "created_at": c["created_at"], "judge_passed": c["judge_passed"]}}
            for score in scores]


class CorrectionIn(BaseModel):
    result_id: UUID
    metric: str = Field(min_length=1, max_length=40)


class MarkIn(CorrectionIn):
    reason: str = Field(min_length=1, max_length=500)

    @field_validator("reason")
    @classmethod
    def says_something(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("give a reason")
        return value.strip()


def _correction(row: dict, scores: dict) -> dict:
    now = scores.get(_verdict_key(row))
    return {
        "result_id": str(row["result_id"]), "metric": row["metric"], "passed": not row["judge_passed"],
        "reason": row["reason"], "created_at": row["created_at"],
        "judge": {"model": row["judge"], "passed": row["judge_passed"], "rationale": row["judge_rationale"]},
        # Another evaluation may have changed the verdict since, or removed it.
        "judge_now": None if now is None else now["passed"],
    }


@router.get("/runs/{run_id}/corrections")
def get_corrections(run_id: UUID, repo: Repository = Depends(get_repository)) -> dict:
    _require_run(repo, run_id)
    rows = repo.list_corrections(str(run_id))
    if not rows:
        return {"available": rows is not None, "corrections": []}
    scores = {_verdict_key(s): s for s in repo.list_scores(str(run_id)) if _of_the_judge(s)}
    return {"available": True, "corrections": [_correction(row, scores) for row in rows]}


@router.post("/runs/{run_id}/corrections", status_code=201)
def post_correction(run_id: UUID, body: MarkIn, repo: Repository = Depends(get_repository)) -> dict:
    """The owner says that a verdict of the judge is wrong. The verdict, the pass
    rates, comparisons and gate results stay as they are."""
    _require_run(repo, run_id)
    wanted = (str(body.result_id), body.metric)
    score = next((s for s in repo.list_scores(str(run_id)) if _verdict_key(s) == wanted), None)
    if score is None:
        raise HTTPException(404, "this run has no verdict with that result and metric")
    if not _of_the_judge(score):
        raise HTTPException(422, "only a verdict of the judge can be marked: the rules are not the judge")
    row = {"result_id": wanted[0], "metric": body.metric, "reason": body.reason, "judge": score["judge"],
           "judge_passed": score["passed"], "judge_rationale": score.get("rationale")}
    if not repo.set_correction(row):
        raise HTTPException(409, NO_CORRECTIONS)
    stored = next(c for c in repo.list_corrections(str(run_id)) if _verdict_key(c) == wanted)
    return _correction(stored, {wanted: score})


@router.post("/runs/{run_id}/corrections/delete")
def delete_correction(run_id: UUID, body: CorrectionIn, repo: Repository = Depends(get_repository)) -> dict:
    """Take a mark back."""
    _require_run(repo, run_id)
    wanted = (str(body.result_id), body.metric)
    mine = any(_verdict_key(c) == wanted for c in repo.list_corrections(str(run_id)) or [])
    if not mine or not repo.delete_correction(*wanted):
        raise HTTPException(404, "this run has no mark with that result and metric")
    return {"deleted": True}


@router.get("/runs/{run_id}/summary")
def get_summary(run_id: UUID, repo: Repository = Depends(get_repository)) -> dict:
    _require_run(repo, run_id)
    return summarize(repo, str(run_id))


def _reported(repo: Repository, run_id: UUID, make):
    loaded = repo.load_report(str(run_id))
    if loaded is None or is_final(loaded["run"]):
        raise HTTPException(404, "run not found")
    try:
        return make(loaded)
    except ReportError as exc:
        raise HTTPException(409, str(exc)) from None


def _file(content: str, kind: str, name: str) -> Response:
    # The content comes from outside: a browser must save it, and run nothing in it.
    return Response(content, media_type=f"{kind}; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="{name}"', "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": f"{CONTENT_POLICY}; sandbox", "Cache-Control": "no-store"})


@router.get("/runs/{run_id}/report")
def get_report(run_id: UUID, repo: Repository = Depends(get_repository)) -> dict:
    return _reported(repo, run_id, build_report)


@router.get("/runs/{run_id}/report.html")
def get_report_page(run_id: UUID, repo: Repository = Depends(get_repository)) -> Response:
    page = html_page(_reported(repo, run_id, build_report))
    return _file(page, "text/html", f"quality-report-{run_id}.html")


@router.get("/runs/{run_id}/report.csv")
def get_report_table(run_id: UUID, repo: Repository = Depends(get_repository)) -> Response:
    table = csv_table(_reported(repo, run_id, result_rows))
    return _file(table, "text/csv", f"quality-results-{run_id}.csv")


class ComparisonIn(BaseModel):
    baseline_run_id: UUID
    candidate_run_id: UUID
    min_effect: float = Field(DEFAULT_MIN_EFFECT, ge=0, le=1)
    confidence: float = Field(DEFAULT_CONFIDENCE, ge=0.5, le=0.999)


COMPARISON_FIELDS = ("id", "created_at", "baseline_run_id", "candidate_run_id", "verdict", *NAMES)


@router.post("/comparisons", status_code=201)
def post_comparison(
    body: ComparisonIn, repo: Repository = Depends(get_repository)
) -> dict:
    try:
        return compare_runs(
            repo, str(body.baseline_run_id), str(body.candidate_run_id),
            body.min_effect, body.confidence,
        )
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from None
    except ComparisonError as exc:
        raise HTTPException(422, str(exc)) from None


@router.get("/comparisons")
def get_comparisons(
    limit: int = Query(50, ge=1, le=200), repo: Repository = Depends(get_repository),
    caller: Caller = Depends(current_caller),
) -> list[dict]:
    rows = repo.list_comparisons(limit, caller.scope)
    return [{f: c[f] for f in COMPARISON_FIELDS} for c in rows]


@router.get("/comparisons/{comparison_id}")
def get_comparison(
    comparison_id: UUID, repo: Repository = Depends(get_repository)
) -> dict:
    found = repo.get_comparison(str(comparison_id))
    if found is None:
        raise HTTPException(404, "comparison not found")
    return found


class GateIn(BaseModel):
    baseline_run_id: UUID
    candidate_run_id: UUID
    policy: dict = Field(default_factory=dict)


GATE_FIELDS = (
    "id", "created_at", "verdict", "comparison_id", "baseline_run_id", "candidate_run_id", *NAMES
)


def _with_comparison(gate: dict, comparison: dict | None) -> dict:
    """`comparison` is None if its runs were deleted; then there are no names."""
    names = {name: (comparison or {}).get(name) for name in NAMES}
    return {**gate, **names, "comparison": comparison}


@router.post("/gate", status_code=201)
def post_gate(body: GateIn, repo: Repository = Depends(get_repository),
              caller: Caller = Depends(current_caller)) -> dict:
    try:
        policy = make_policy(body.policy)
        report = compare_runs(
            repo, str(body.baseline_run_id), str(body.candidate_run_id),
            policy["min_effect"], policy["confidence"],
        )
        result = evaluate(report, policy)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from None
    except (ComparisonError, GateError) as exc:
        raise HTTPException(422, str(exc)) from None
    gate = repo.create_gate({
        "comparison_id": report["id"],
        "baseline_run_id": report["baseline_run_id"],
        "candidate_run_id": report["candidate_run_id"],
        "policy": policy,
        "warnings": result["warnings"],
    }, result["verdict"], result["reasons"], owner_id=caller.user_id)
    return _with_comparison(gate, report)


@router.get("/gate")
def get_gates(
    limit: int = Query(50, ge=1, le=200), repo: Repository = Depends(get_repository),
    caller: Caller = Depends(current_caller),
) -> list[dict]:
    return [{f: g[f] for f in GATE_FIELDS} for g in repo.list_gates(limit, caller.scope)]


@router.get("/gate/{gate_id}")
def get_gate(gate_id: UUID, repo: Repository = Depends(get_repository)) -> dict:
    found = repo.get_gate(str(gate_id))
    if found is None:
        raise HTTPException(404, "gate result not found")
    return _with_comparison(found, repo.get_comparison(found["comparison_id"]))


NO_AI = ("allow_external_llm is not set, so nothing is sent to an AI provider: the questions are made from "
         "templates only. Set it to let a free-tier provider read the seed file or the facts and write questions, "
         "and only for synthetic or public texts")


class GenerateIn(BaseModel):
    seed_text: str | None = Field(None, max_length=200_000)
    categories: list[str] | None = None
    size: int = 240
    seed: int = Field(7, ge=0, lt=2**31)
    keep_suspect: bool = False
    allow_external_llm: bool = False
    use_llm: bool = True
    max_llm_calls: int = Field(10, ge=0, le=50)
    name: str | None = Field(None, min_length=1)
    public_attacks: bool = False
    held_out: bool = False


@router.post("/apps/{app_id}/agent-suite", status_code=201)
def agent_suite(app_id: UUID, pack: dict, repo: Repository = Depends(get_repository)) -> dict:
    """A suite from a pack for a chatbot that acts through tools (app/packs/agent.py)."""
    app = require_active_app(repo, app_id)
    try:
        name, cases = pack_cases(pack)
    except GeneratorError as exc:
        raise HTTPException(422, str(exc)) from None
    return {"suite_id": repo.create_suite(str(app_id), name, "agent", cases, **suite_cap(app)), "cases": len(cases)}


@router.post("/apps/{app_id}/conversation-suite", status_code=201)
def conversation_suite(app_id: UUID, pack: dict, repo: Repository = Depends(get_repository)) -> dict:
    """A suite of follow-up questions, each after a written conversation
    (app/packs/conversation.py)."""
    app = require_active_app(repo, app_id)
    try:
        name, cases = conversation_cases(pack)
    except GeneratorError as exc:
        raise HTTPException(422, str(exc)) from None
    made = {"suite_id": repo.create_suite(str(app_id), name, CONVERSATION, cases, **suite_cap(app)),
            "cases": len(cases)}
    if not takes_history(connection(app).body):
        made["warning"] = f"a run will be refused: {NO_HISTORY}"
    return made


class ImportIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filename: str = Field(min_length=1, max_length=200)
    content_base64: str = Field(max_length=MAX_IMPORT_BYTES * 4 // 3 + 4)
    version_label: str = Field(min_length=1, max_length=200)
    suite_name: str | None = Field(None, min_length=1, max_length=200)
    suite_id: UUID | None = None


@router.post("/apps/{app_id}/imports", status_code=201)
def post_import(app_id: UUID, body: ImportIn, background: BackgroundTasks,
                repo: Repository = Depends(get_repository)) -> dict:
    """A run from a file of recorded questions and answers, scored by the fixed
    rules. The chatbot is not called (app/core/imports.py)."""
    app = require_active_app(repo, app_id)
    try:
        content = base64.b64decode(body.content_base64, validate=True)
        made = import_records(
            repo, app, read_records(body.filename, content), body.filename, body.version_label,
            body.suite_name, str(body.suite_id) if body.suite_id else None)
    except binascii.Error:
        raise HTTPException(422, "content_base64 is not base64") from None
    except GeneratorError as exc:
        raise HTTPException(422, str(exc)) from None
    background.add_task(evaluate_in_background, repo, made["run_id"], use_judge=False)
    return made


@router.post("/apps/{app_id}/generate-suite", status_code=202)
def post_generate(
    app_id: UUID,
    body: GenerateIn,
    background: BackgroundTasks,
    repo: Repository = Depends(get_repository),
    factory: AdapterFactory = Depends(get_adapter_factory),
    caller: Caller = Depends(current_caller),
) -> dict:
    fields = body.model_dump(exclude={"name"}, exclude_none=True)
    if not caller.operator:  # templates only: no AI for other users
        fields.update(use_llm=False, allow_external_llm=False)
    options = Options(**fields)
    require_active_app(repo, app_id)
    try:
        suite_id = create_suite_shell(repo, str(app_id), body.name, options)
    except TooManyGenerations as exc:
        raise HTTPException(429, str(exc)) from None
    except GeneratorError as exc:
        raise HTTPException(422, str(exc)) from None
    background.add_task(fill_in_background, repo, suite_id, options, adapter_factory=factory)
    started = {"suite_id": suite_id, "status": "running"}
    if options.use_llm and not options.allow_external_llm and caller.operator:
        started["warning"] = NO_AI
    return started


@router.get("/suites/{suite_id}/generation")
def get_generation(suite_id: UUID, repo: Repository = Depends(get_repository)) -> dict:
    suite = repo.get_suite(str(suite_id))
    if suite is None:
        raise HTTPException(404, "suite not found")
    metadata = suite.get("metadata")
    return {
        "suite_id": str(suite_id),
        "status": suite.get("generation_status"),
        "error": suite.get("generation_error"),
        "incomplete": bool((metadata or {}).get("incomplete")),
        "metadata": metadata,
    }


class FinalCheckIn(BaseModel):
    app_version_id: UUID
    baseline_check_id: UUID | None = None
    repeats: int = Field(final_check.REPEATS, ge=1, le=5)
    policy: dict = Field(default_factory=dict)


def _require_suite(repo: Repository, suite_id: UUID) -> str:
    if repo.get_suite(str(suite_id)) is None:
        raise HTTPException(404, "suite not found")
    return str(suite_id)


@router.post("/suites/{suite_id}/final-check", status_code=202)
def post_final_check(
    suite_id: UUID,
    body: FinalCheckIn,
    background: BackgroundTasks,
    response: Response,
    repo: Repository = Depends(get_repository),
    factory: AdapterFactory = Depends(get_adapter_factory),
) -> dict:
    """Run only the held-out questions. With too few of them nothing is sent."""
    suite = _require_suite(repo, suite_id)
    held = final_check.size(repo, suite)
    if not held["can_judge"]:
        response.status_code = 200
        return {"id": None, "status": "not started", "verdict": final_check.TOO_FEW, **held}
    try:
        check_id = final_check.start(
            repo, suite, str(body.app_version_id),
            body.baseline_check_id and str(body.baseline_check_id), body.repeats, body.policy)
    except TooManyRuns as exc:
        raise HTTPException(429, str(exc)) from None
    except ValueError as exc:  # CheckError and GateError too
        raise HTTPException(422, str(exc)) from None
    background.add_task(final_check.run_check, repo, check_id, factory)
    return {"id": check_id, "status": "running", "verdict": None, **held}


@router.get("/suites/{suite_id}/final-check")
def get_final_checks(suite_id: UUID, repo: Repository = Depends(get_repository)) -> dict:
    suite = _require_suite(repo, suite_id)
    return {**final_check.size(repo, suite), "checks": final_check.checks_of(repo, suite)}


@router.get("/suites/{suite_id}/final-check/{check_id}")
def get_final_check(suite_id: UUID, check_id: UUID, repo: Repository = Depends(get_repository)) -> dict:
    run = final_check.check_of(repo, str(suite_id), str(check_id))
    if run is None:
        raise HTTPException(404, "final check not found")
    return final_check.result(repo, run)

