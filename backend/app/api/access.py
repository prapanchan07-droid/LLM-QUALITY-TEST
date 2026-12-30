"""With sign-in, a caller reaches only what is theirs.

Everything belongs to an app, and an app to its owner: versions, suites, runs
and comparisons follow the app. A gate result has its own owner, because it
stays when its runs are deleted. What has no owner is the operator's.

This runs before every route of the API (app/main.py). It checks each id that a
request names, in the path, the query or the body, so a route needs no check of
its own. Lists are limited by Caller.scope. Another user's thing is answered
like one that does not exist. Without sign-in nothing is checked.
"""

import asyncio
import logging
import time
import uuid

from fastapi import Depends, HTTPException, Request

from app.api.auth import Caller, current_caller
from app.api.routes import get_repository
from app.config import get_secret
from app.core.repository import Repository

logger = logging.getLogger(__name__)

# A token stays good until it runs out, up to an hour. So whether its user still
# exists is asked, and remembered this long (T75).
ACCOUNT_SECONDS = 30
_accounts: dict[str, tuple[float, bool | None]] = {}  # user id: (when asked, there)

# The names under which a request can name a thing, and the kind of thing.
ID_KINDS = {
    "app_id": "app", "app_version_id": "app_version", "suite_id": "suite", "run_id": "run",
    "baseline_run_id": "run", "candidate_run_id": "run", "comparison_id": "comparison",
    "gate_id": "gate", "check_id": "run", "baseline_check_id": "run",
}
# These are looked up together with their app or suite, which is checked. An AI draft
# of a repository (job_id) is found only by the user who started it.
WITHIN_A_PARENT = ("case_id", "fact_id", "job_id")
NOT_FOUND = {
    "app": "app not found", "app_version": "app version not found", "suite": "suite not found",
    "run": "run not found", "comparison": "comparison not found", "gate": "gate result not found",
}
# Each of these sends texts to an AI provider, on the operator's free quota.
AI_SWITCHES = ("judge", "allow_external_llm", "allow_claude")
AI_FOR_OPERATOR = "the AI features are for the platform's operator only"


def _off(value) -> bool:
    return value is None or str(value).lower() in ("false", "0", "off", "f", "no", "n", "")


async def _named(request: Request) -> list[tuple[str, object]]:
    """Every (name, value) of the path, the query and a JSON body."""
    named = [*request.path_params.items(), *request.query_params.multi_items()]
    if await request.body():
        try:
            body = await request.json()
        except ValueError:  # the route refuses it
            return named
        if isinstance(body, dict):
            named += body.items()
    return named


async def _require_account(repo: Repository, user_id: str) -> None:
    """401 once the user was deleted or blocked."""
    if (get_secret("QE_ACCOUNT_CHECK") or "").strip().lower() == "off":
        return
    known = _accounts.get(user_id)
    if known is None or time.monotonic() - known[0] >= ACCOUNT_SECONDS:
        known = (time.monotonic(), await asyncio.to_thread(repo.account_active, user_id))
        _accounts[user_id] = known
    if known[1] is None:
        logger.error("accounts cannot be read: give the database user SELECT on auth.users, or set "
                     "QE_ACCOUNT_CHECK=off to let tokens run out by themselves")
        raise HTTPException(503, "your account could not be checked: tell the operator of this platform")
    if not known[1]:
        raise HTTPException(401, "this account was deleted or blocked", headers={"WWW-Authenticate": "Bearer"})


async def guard(
    request: Request,
    caller: Caller = Depends(current_caller),
    repo: Repository = Depends(get_repository),
) -> None:
    if caller.user_id is None:
        return
    if not caller.operator:
        await _require_account(repo, caller.user_id)
    unknown = set(request.path_params) - set(ID_KINDS) - set(WITHIN_A_PARENT)
    if unknown:  # a new kind of id that nobody added here
        raise HTTPException(404, "not found")
    for name, value in await _named(request):
        if name in AI_SWITCHES and not caller.operator and not _off(value):
            raise HTTPException(403, AI_FOR_OPERATOR)
        # null names nothing, as if it were left out. The route refuses it where an id is needed.
        if name not in ID_KINDS or value is None:
            continue
        kind, found = ID_KINDS[name], None
        try:
            key = str(uuid.UUID(value)) if isinstance(value, str) else None
        except ValueError:
            key = None
        if key:
            found = await asyncio.to_thread(repo.owner_of, kind, key)
        if found is None or not caller.owns(found["owner_id"]):
            raise HTTPException(404, NOT_FOUND[kind])
