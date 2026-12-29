"""POST /apps/{id}/repo-analysis: the fixed checks of a public GitHub repository
(T56), taking over what the owner picks of them (T58), and suggestions of an AI
from texts that the owner saw first (T59).

For the operator only. A result is returned and not stored; only what is picked
and confirmed is saved. No text of the repository is logged, and an error says
only what is safe to show.
"""

import logging
import secrets
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from uuid import UUID

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from app.api.auth import Caller, current_caller
from app.adapters.keys import app_key
from app.api.routes import _checked_settings, get_repository, require_app
from app.config import get_secret
from app.core.llm_client import LLMClient, get_client
from app.core.repository import Repository
from app.generator.profile import about_of
from app.generator.seed import GeneratorError
from app.repo_analysis import RateLimited, RepoError, TooSlow, Unreachable, drafting, parse_link
from app.repo_analysis.sending import fingerprint, outgoing
from app.repo_analysis.service import analyse_link
from app.repo_analysis.take import Changed, is_pinned, pinned_link, plan, suggestions

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/apps/{app_id}/repo-analysis")

PER_DAY = 10
DAY_S = 86_400
OPERATOR_ONLY = "repository analysis is for the platform's operator only"
BUSY = "another repository analysis is running. Try again when it has finished"
FAILED = "the analysis failed"
NOT_PINNED = "give the link of the suggestions: it names the commit that was shown"
PREVIEW_NOT_PINNED = "give the link of the preview: it names the commit that was shown"
NOTICE = ("Sending gives the chosen texts, their file names and the instructions shown here to a free AI provider, "
          "which may keep them. Read the texts first and send only synthetic or public text, nothing personal. "
          "A repository that is public can still hold personal data. A secret written in ordinary words, with "
          "nothing that calls it one, is not found.")
ALLOW = "nothing is sent without allow_external_llm. " + NOTICE
NO_PROVIDER = "no AI provider is set up"
CHANGED = "what would be sent is no longer what the preview showed: nothing was sent. Preview again"
UNKNOWN_TEXT = "a chosen text is not in the preview: nothing was sent"
UNCONFIRMED = ("a chosen text has a warning that is not confirmed: read its lines and name its id in "
               "confirmed_warnings. Nothing was sent")
JOB_RUNNING = "another AI draft of a repository is running. Try again when it has finished"
NO_JOB = "no such AI draft. A finished one is kept for an hour, and a restart of the server drops it"
DRAFT_FAILED = "the draft failed"


def _refused(status: int, detail: str, retry_at: float | None) -> JSONResponse:
    """A refusal that says when to try again."""
    if retry_at is None:
        return JSONResponse({"detail": detail}, status_code=status)
    at = datetime.fromtimestamp(retry_at, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return JSONResponse({"detail": detail, "retry_at": at}, status_code=status,
                        headers={"Retry-After": str(max(1, int(retry_at - time.time())))})


class Turns:
    """One analysis at a time, and PER_DAY of them in 24 hours for each user.

    Kept in memory, because nothing about an analysis is stored: a restart of the
    server forgets the count, and each server process would count for itself."""

    def __init__(self, per_day: int = PER_DAY, clock=time.time):
        self.per_day, self._clock = per_day, clock
        self._lock = threading.Lock()
        self._running = False
        self._used: dict[str, list[float]] = {}

    def _recent(self, user: str) -> list[float]:
        since = self._clock() - DAY_S
        self._used[user] = [at for at in self._used.get(user, []) if at > since]
        return self._used[user]

    def take(self, user: str) -> float | JSONResponse:
        """A ticket to run now, or the refusal."""
        with self._lock:
            if self._running:
                return _refused(429, BUSY, None)
            used = self._recent(user)
            if len(used) >= self.per_day:
                again = used[0] + DAY_S
                return _refused(429, f"the limit of {self.per_day} repository analyses in 24 hours is used up. "
                                     f"Try again after {datetime.fromtimestamp(again, timezone.utc):%H:%M} UTC", again)
            self._running = True
            ticket = self._clock()
            used.append(ticket)
            return ticket

    def done(self, user: str, ticket: float, counts: bool) -> int:
        """Ends the turn. One that could not be made is given back. How many are left."""
        with self._lock:
            self._running = False
            used = self._recent(user)
            if not counts and ticket in used:
                used.remove(ticket)
            return self.per_day - len(used)


_TURNS = Turns()


def get_turns() -> Turns:
    return _TURNS


def get_transport() -> httpx.BaseTransport | None:
    return None  # tests put a made-up GitHub here


def get_github_token() -> str | None:
    return get_secret("QE_GITHUB_TOKEN")  # optional. Never log, return or print it


class AnalysisIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(min_length=1, max_length=2000)


@router.post("")
def analyse_repository(  # not async: it blocks, so FastAPI gives it a thread
    app_id: UUID,
    body: AnalysisIn,
    response: Response,
    repo: Repository = Depends(get_repository),
    caller: Caller = Depends(current_caller),
    turns: Turns = Depends(get_turns),
    transport: httpx.BaseTransport | None = Depends(get_transport),
    token: str | None = Depends(get_github_token),
):
    if not caller.operator:
        raise HTTPException(403, OPERATOR_ONLY)
    require_app(repo, app_id)
    try:
        parse_link(body.url)  # a link that is wrong costs no turn
    except RepoError as exc:
        raise HTTPException(422, str(exc)) from None
    read = _read(app_id, body.url, caller, turns, transport, token)
    if isinstance(read, JSONResponse):
        return read
    result, keep, left = read
    app = require_app(repo, app_id)
    facts = repo.list_facts(str(app_id))
    with _quiet(app_id):
        offered = suggestions(result, keep["documents"], keep["hidden"], app, facts)
    response.headers["Cache-Control"] = "no-store"
    return {**result, "suggestions": offered, "analyses_left_today": left}


@contextmanager
def _quiet(app_id: UUID):
    """An unexpected error can hold words of the repository: only its kind is logged."""
    try:
        yield
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("repository analysis of app %s failed: %s", app_id, type(exc).__name__)
        raise HTTPException(500, FAILED) from None


def _read(app_id: UUID, url: str, caller: Caller, turns: Turns, transport, token) -> tuple | JSONResponse:
    """(findings, what take.py needs, analyses left), within the limits, or the refusal."""
    user = caller.user_id or ""
    ticket = turns.take(user)
    if isinstance(ticket, JSONResponse):
        return ticket
    counts, left, keep, started = True, 0, {}, time.monotonic()
    try:
        result = analyse_link(url, transport=transport, token=token, keep=keep)
    except RateLimited as exc:
        counts = False
        return _refused(429, str(exc), exc.retry_at)
    except Unreachable as exc:
        counts = False
        raise HTTPException(502, str(exc)) from None
    except TooSlow as exc:
        raise HTTPException(504, str(exc)) from None
    except RepoError as exc:
        raise HTTPException(422, str(exc)) from None
    except Exception as exc:  # its words could be words of the repository: only its kind is logged
        logger.error("repository analysis of app %s failed: %s", app_id, type(exc).__name__)
        raise HTTPException(500, FAILED) from None
    finally:
        left = turns.done(user, ticket, counts)
    logger.info("repository analysis of app %s took %.1f s", app_id, time.monotonic() - started)
    return result, keep, left


class _Picked(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FactPick(_Picked):
    key: str = Field(max_length=32)
    replaces: str | None = Field(None, max_length=40)  # the id of the fact shown as `current`
    old_answer: str | None = Field(None, max_length=2000)  # its answer, as shown


class ConnectionPick(_Picked):
    key: str = Field(max_length=32)
    old_message_field: str | None = Field(None, max_length=200)  # both as shown
    old_reply_path: str | None = Field(None, max_length=600)


class TakeIn(_Picked):
    """Only what is picked here is saved. There is no field for an address, a key
    or a header, and no value of the repository is taken from the request."""

    url: str = Field(min_length=1, max_length=2000)  # `suggestions.link`
    confirmed: bool
    facts: list[FactPick] = Field([], max_length=200)
    off_topic_questions: list[str] = Field([], max_length=200)
    tools: list[str] = Field([], max_length=200)
    connection: ConnectionPick | None = None
    agent_pack: list[str] = Field([], max_length=100)  # tool names; the pack is returned, not saved


@router.post("/take")
def take(  # not async, as above
    app_id: UUID,
    body: TakeIn,
    response: Response,
    repo: Repository = Depends(get_repository),
    caller: Caller = Depends(current_caller),
    turns: Turns = Depends(get_turns),
    transport: httpx.BaseTransport | None = Depends(get_transport),
    token: str | None = Depends(get_github_token),
):
    """The repository is read again, at the commit that was shown, so that what is
    saved comes from there and passed the same removals."""
    if not caller.operator:
        raise HTTPException(403, OPERATOR_ONLY)
    require_app(repo, app_id)
    if not body.confirmed:
        raise HTTPException(422, "nothing is saved without confirmed")
    if not (body.facts or body.off_topic_questions or body.tools or body.connection or body.agent_pack):
        raise HTTPException(422, "nothing is picked")
    try:
        parse_link(body.url)
    except RepoError as exc:
        raise HTTPException(422, str(exc)) from None
    if not is_pinned(body.url):
        raise HTTPException(422, NOT_PINNED)
    read = _read(app_id, body.url, caller, turns, transport, token)
    if isinstance(read, JSONResponse):
        return read
    result, keep, left = read
    app = require_app(repo, app_id)  # as it is now
    facts = repo.list_facts(str(app_id))
    with _quiet(app_id):
        try:
            changes = plan(body.model_dump(), result, keep["documents"], keep["hidden"], app, facts)
        except Changed as exc:
            raise HTTPException(409, str(exc)) from None
        except GeneratorError as exc:
            raise HTTPException(422, str(exc)) from None
    fields = dict(changes.profile)
    if changes.http:  # checked like a change on the connection screen, before anything is saved
        stored = (app.get("profile") or {}).get("http")
        fields["http"] = _checked_settings(stored, changes.http, app_key(repo, app))
    if changes.new_facts:
        repo.replace_facts(str(app_id), [], changes.new_facts)
    for fact_id, new in changes.changed_facts:
        repo.update_fact(str(app_id), fact_id, new)
    if fields:
        repo.update_app(str(app_id), {"profile": fields})
    response.headers["Cache-Control"] = "no-store"
    return {"saved": changes.saved, "agent_pack": changes.agent_pack, "analyses_left_today": left}


# --- suggestions of an AI (T59) ---


class Jobs:
    """The AI drafts of this server process: one at a time, kept in memory for an
    hour after it ends, because nothing of an analysis is stored."""

    KEEP_S = 3600

    def __init__(self, clock=time.time):
        self._clock, self._lock = clock, threading.Lock()
        self._jobs: dict[str, dict] = {}

    def _forget_old(self) -> None:
        since = self._clock() - self.KEEP_S
        self._jobs = {i: job for i, job in self._jobs.items() if job["ended"] is None or job["ended"] > since}

    def start(self, user: str, app_id: str) -> str | None:
        """The id of a new job, or None while another one runs."""
        with self._lock:
            self._forget_old()
            if any(job["ended"] is None for job in self._jobs.values()):
                return None
            job_id = secrets.token_hex(16)
            self._jobs[job_id] = {"user": user, "app": app_id, "ended": None,
                                  "outcome": {"status": "running"}}
            return job_id

    def drop(self, job_id: str) -> None:
        with self._lock:
            self._jobs.pop(job_id, None)

    def finish(self, job_id: str, outcome: dict) -> None:
        with self._lock:
            if job_id in self._jobs:
                self._jobs[job_id].update(ended=self._clock(), outcome=outcome)

    def get(self, job_id: str, user: str, app_id: str) -> dict | None:
        with self._lock:
            self._forget_old()
            job = self._jobs.get(job_id)
            return job["outcome"] if job and (job["user"], job["app"]) == (user, app_id) else None


_JOBS = Jobs()


def get_jobs() -> Jobs:
    return _JOBS


def get_llm() -> LLMClient:
    return get_client()  # tests put a made-up provider here


def _texts_to_send(app: dict, result: dict, keep: dict, client: LLMClient) -> tuple[list, list, list, list, str]:
    """(texts, held back, fixed instructions, providers, fingerprint): all that a
    preview shows, made the same way for the preview and for sending."""
    texts, held = outgoing(result, keep, about_of(app).secret_phrases)
    fixed, providers = drafting.fixed_instructions(), client.serving("generate")
    return texts, held, fixed, providers, fingerprint(result["repository"]["commit"], texts, fixed, providers)


@router.post("/ai/preview")
def preview(  # not async, as above
    app_id: UUID,
    body: AnalysisIn,
    response: Response,
    repo: Repository = Depends(get_repository),
    caller: Caller = Depends(current_caller),
    turns: Turns = Depends(get_turns),
    transport: httpx.BaseTransport | None = Depends(get_transport),
    token: str | None = Depends(get_github_token),
    client: LLMClient = Depends(get_llm),
):
    """Every text that could be sent, exactly as it would be sent. Sends nothing."""
    if not caller.operator:
        raise HTTPException(403, OPERATOR_ONLY)
    require_app(repo, app_id)
    try:
        parse_link(body.url)
    except RepoError as exc:
        raise HTTPException(422, str(exc)) from None
    read = _read(app_id, body.url, caller, turns, transport, token)
    if isinstance(read, JSONResponse):
        return read
    result, keep, left = read
    app = require_app(repo, app_id)
    with _quiet(app_id):
        texts, held, fixed, providers, printed = _texts_to_send(app, result, keep, client)
        shown = [{**{name: t[name] for name in ("id", "kind", "file", "line", "name", "removed", "warnings")},
                  "text": "\n\n".join(t["blocks"])} for t in texts]
        link = pinned_link(result["repository"])
    response.headers["Cache-Control"] = "no-store"
    return {"link": link, "texts": shown, "held_back": held, "instructions": fixed, "providers": providers,
            "notice": NOTICE, "fingerprint": printed, "analyses_left_today": left}


class SendIn(_Picked):
    url: str = Field(min_length=1, max_length=2000)  # `link` of the preview
    fingerprint: str = Field(min_length=64, max_length=64)
    texts: list[str] = Field(min_length=1, max_length=100)  # ids from the preview
    confirmed_warnings: list[str] = Field(default_factory=list, max_length=100)  # ids of chosen texts with a warning
    allow_external_llm: bool = False


@router.post("/ai", status_code=202)
def send_to_ai(  # not async, as above
    app_id: UUID,
    body: SendIn,
    response: Response,
    background: BackgroundTasks,
    repo: Repository = Depends(get_repository),
    caller: Caller = Depends(current_caller),
    turns: Turns = Depends(get_turns),
    transport: httpx.BaseTransport | None = Depends(get_transport),
    token: str | None = Depends(get_github_token),
    client: LLMClient = Depends(get_llm),
    jobs: Jobs = Depends(get_jobs),
):
    """The texts are made again from the same commit, and are sent only if they
    are the ones that the preview showed."""
    if not caller.operator:
        raise HTTPException(403, OPERATOR_ONLY)
    require_app(repo, app_id)
    if not body.allow_external_llm:
        raise HTTPException(422, ALLOW)
    try:
        parse_link(body.url)
    except RepoError as exc:
        raise HTTPException(422, str(exc)) from None
    if not is_pinned(body.url):
        raise HTTPException(422, PREVIEW_NOT_PINNED)
    if not any(provider["ready"] for provider in client.serving("generate")):
        raise HTTPException(503, NO_PROVIDER)
    job_id = jobs.start(caller.user_id or "", str(app_id))
    if job_id is None:
        raise HTTPException(429, JOB_RUNNING)
    started = False
    try:
        read = _read(app_id, body.url, caller, turns, transport, token)
        if isinstance(read, JSONResponse):
            return read
        result, keep, left = read
        app = require_app(repo, app_id)
        facts = repo.list_facts(str(app_id))
        with _quiet(app_id):
            texts, _, _, _, printed = _texts_to_send(app, result, keep, client)
            if printed != body.fingerprint:
                raise HTTPException(409, CHANGED)
            chosen = [t for t in texts if t["id"] in set(body.texts)]
            if len(chosen) != len(set(body.texts)):
                raise HTTPException(422, UNKNOWN_TEXT)
            if any(t["warnings"] and t["id"] not in body.confirmed_warnings for t in chosen):
                raise HTTPException(422, UNCONFIRMED)
            most = drafting.calls(drafting.material(chosen))
            if most > drafting.MAX_CALLS:
                raise HTTPException(422, f"these texts need {most} requests to the AI, more than "
                                         f"{drafting.MAX_CALLS}. Choose fewer of them")
            hidden = sorted(set(keep["hidden"]) | set(about_of(app).secret_phrases))
        background.add_task(_draft, jobs, job_id, app_id, chosen, facts, hidden, client)
        started = True
    finally:
        if not started:
            jobs.drop(job_id)
    response.headers["Cache-Control"] = "no-store"
    return {"job": job_id, "llm_requests_at_most": most, "analyses_left_today": left}


def _draft(jobs: Jobs, job_id: str, app_id: UUID, texts: list, facts: list, hidden: list, client: LLMClient) -> None:
    outcome = {"status": "failed", "detail": DRAFT_FAILED}
    try:
        client.budget.reset_run()
        outcome = {"status": "done", "result": drafting.suggest(texts, facts, hidden, client)}
    except GeneratorError as exc:  # our own words
        outcome = {"status": "failed", "detail": str(exc)}
    except Exception as exc:  # its words could be words of the repository
        logger.error("the AI draft of a repository for app %s failed: %s", app_id, type(exc).__name__)
    finally:
        jobs.finish(job_id, outcome)


@router.get("/ai/{job_id}")
def ai_draft(
    app_id: UUID,
    job_id: str,
    response: Response,
    repo: Repository = Depends(get_repository),
    caller: Caller = Depends(current_caller),
    jobs: Jobs = Depends(get_jobs),
) -> dict:
    if not caller.operator:
        raise HTTPException(403, OPERATOR_ONLY)
    require_app(repo, app_id)
    outcome = jobs.get(job_id, caller.user_id or "", str(app_id))
    if outcome is None:
        raise HTTPException(404, NO_JOB)
    response.headers["Cache-Control"] = "no-store"
    return outcome
