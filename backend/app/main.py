"""FastAPI application entry point."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from psycopg.errors import QueryCanceled
from psycopg_pool import PoolTimeout

from app.api.auth import AdminKeyMiddleware, warn_if_open
from app.api.routes import router
from app.db import close_pool, open_pool

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    warn_if_open()
    open_pool()
    yield
    close_pool()


app = FastAPI(title="LLM Quality Engineering Platform", lifespan=lifespan)
# Added first so that CORS wraps it: a 401 still carries the CORS headers, and
# preflight requests (which have no key) are answered by CORS.
app.add_middleware(AdminKeyMiddleware)
# The dashboard's dev server only.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type"],
    allow_credentials=False,
)
app.include_router(router)


@app.exception_handler(QueryCanceled)  # statement timeout, after any retry
@app.exception_handler(PoolTimeout)  # no connection within the pool's wait
def database_timeout(request: Request, exc: Exception) -> JSONResponse:
    logger.error("%s %s: database timed out (%s)", request.method, request.url.path,
                 type(exc).__name__)
    return JSONResponse({"detail": "database timed out"}, status_code=503)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
