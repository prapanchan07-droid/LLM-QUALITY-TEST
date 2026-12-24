"""PostgreSQL connection pool.

Connections are in autocommit mode: a single statement costs one round trip
instead of three (begin, statement, commit). Anything that needs several
statements to succeed together must use `conn.transaction()`.
"""

import logging
from collections.abc import Iterator
from contextlib import contextmanager

from psycopg import Connection
from psycopg_pool import ConnectionPool, PoolTimeout

from app.config import get_settings

_pool: ConnectionPool | None = None
logger = logging.getLogger(__name__)

# Numbers only, so a log line can never hold the database URL.
STAT_NAMES = ("pool_size", "pool_available", "requests_waiting", "connections_errors")


def open_pool() -> ConnectionPool | None:
    """Open the pool if DATABASE_URL is set. Does not block on the database."""
    global _pool
    url = get_settings().database_url
    if _pool is None and url and url.get_secret_value():
        _pool = ConnectionPool(
            url.get_secret_value(),
            min_size=1,
            max_size=5,
            # Supabase's transaction pooler does not support prepared statements.
            kwargs={"prepare_threshold": None, "autocommit": True},
            open=False,
        )
        _pool.open(wait=False)
    return _pool


def get_pool() -> ConnectionPool:
    pool = open_pool()
    if pool is None:
        raise RuntimeError("DATABASE_URL is not set")
    return pool


@contextmanager
def connection() -> Iterator[Connection]:
    """A pooled connection. A pool timeout is logged, without secrets."""
    pool = get_pool()
    try:
        with pool.connection() as conn:
            yield conn
    except PoolTimeout:
        stats = pool.get_stats()
        logger.error("database pool timeout: %s",
                     " ".join(f"{n}={stats.get(n, 0)}" for n in STAT_NAMES))
        raise


def close_pool() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None
