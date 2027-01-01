"""FastAPI application entry point."""

import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from psycopg import OperationalError
from psycopg.errors import QueryCanceled
from psycopg_pool import PoolTimeout

from app.api import profile, repo_analysis
from app.api.access import guard, require_account
from app.api.auth import AuthMiddleware, Caller, current_caller, warn_if_open
from app.api.routes import get_repository, router
from app.core.jobs import Watcher
from app.core.repository import OverLimit, PostgresRepository
from app.db import NoAnswer, close_pool, open_pool

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    warn_if_open()
    watcher = Watcher(PostgresRepository()) if open_pool() else None
    if watcher:
        watcher.start()
    yield
    if watcher:
        watcher.stop()
    close_pool()


def dashboard_origins() -> list[str]:
    """The dashboard's dev server on this machine: port 5173, and the port it was
    started on when that is another one (QE_UI_PORT, set by demo_apps/start_demo.ps1)."""
    ports = ["5173"]
    other = os.environ.get("QE_UI_PORT", "").strip()
    if other.isdigit() and other not in ports:
        ports.append(other)
    return [f"http://{host}:{port}" for port in ports for host in ("localhost", "127.0.0.1")]


app = FastAPI(title="LLM Quality Engineering Platform", lifespan=lifespan)
# Added first so that CORS wraps it: a 401 still carries the CORS headers, and
# preflight requests (which have no key) are answered by CORS.
app.add_middleware(AuthMiddleware)
# The dashboard's dev server only.
app.add_middleware(
    CORSMiddleware,
    allow_origins=dashboard_origins(),
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type"],
    allow_credentials=False,
)
# The guard: with sign-in, only the caller's own things (app/api/access.py).
app.include_router(router, dependencies=[Depends(guard)])
app.include_router(profile.router, dependencies=[Depends(guard)])
app.include_router(repo_analysis.router, dependencies=[Depends(guard)])


@app.exception_handler(OperationalError)  # after any retry
def database_failure(request: Request, exc: Exception) -> JSONResponse:
    """QueryCanceled: statement timeout. PoolTimeout: no working connection in
    time. NoAnswer: the connection went silent. Anything else: it was lost."""
    timed_out = isinstance(exc, (QueryCanceled, PoolTimeout, NoAnswer))
    detail = "database timed out" if timed_out else "database unavailable"
    logger.error("%s %s: %s (%s)", request.method, request.url.path, detail, type(exc).__name__)
    return JSONResponse({"detail": detail}, status_code=503)


@app.exception_handler(OverLimit)
def over_limit(request: Request, exc: OverLimit) -> JSONResponse:
    return JSONResponse({"detail": str(exc)}, status_code=429)


@app.exception_handler(RequestValidationError)
def invalid_request(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Where and what, without what was sent: it can be a key (FastAPI repeats it by default)."""
    errors = [{name: error[name] for name in ("type", "loc", "msg")} for error in exc.errors()]
    return JSONResponse({"detail": errors}, status_code=422)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/me")
async def me(request: Request, caller: Caller = Depends(current_caller)) -> dict:
    """For the dashboard: whether sign-in is on, and what to show. A deleted or
    blocked user is told so here, not shown an empty dashboard."""
    if caller.user_id and not caller.operator:
        # Asked for here, not with Depends: nobody else needs the database for this.
        provider = request.app.dependency_overrides.get(get_repository, get_repository)
        try:
            await require_account(provider(), caller.user_id)
        except HTTPException as exc:
            if exc.status_code == 401:
                raise
        except OperationalError:  # every other route says that the database is away
            pass
    return {"user_id": caller.user_id, "operator": caller.operator, "sign_in": caller.user_id is not None}
