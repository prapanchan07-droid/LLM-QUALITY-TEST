"""POST /apps/{id}/repo-analysis: the fixed checks of a public GitHub repository (T56).

For the operator only. The result is returned and not stored. No text of the
repository is logged, and an error says only what is safe to show.
"""

import logging
import threading
import time
from datetime import datetime, timezone
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from app.api.auth import Caller, current_caller
from app.api.routes import get_repository, require_app
from app.config import get_secret
from app.core.repository import Repository
from app.repo_analysis import RateLimited, RepoError, TooSlow, Unreachable, parse_link
from app.repo_analysis.service import analyse_link

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/apps/{app_id}/repo-analysis")

PER_DAY = 10
DAY_S = 86_400
OPERATOR_ONLY = "repository analysis is for the platform's operator only"
BUSY = "another repository analysis is running. Try again when it has finished"
FAILED = "the analysis failed"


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
    user = caller.user_id or ""
    ticket = turns.take(user)
    if isinstance(ticket, JSONResponse):
        return ticket
    counts, left, started = True, 0, time.monotonic()
    try:
        result = analyse_link(body.url, transport=transport, token=token)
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
    response.headers["Cache-Control"] = "no-store"
    return {**result, "analyses_left_today": left}
