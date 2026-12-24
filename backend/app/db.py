"""PostgreSQL connection pool.

Connections are in autocommit mode: a single statement costs one round trip
instead of three (begin, statement, commit). Anything that needs several
statements to succeed together must use `conn.transaction()`.
"""

import logging
from collections.abc import Iterator
from contextlib import contextmanager

from psycopg import Connection, OperationalError
from psycopg_pool import ConnectionPool, PoolTimeout

from app.config import get_settings

_pool: ConnectionPool | None = None
logger = logging.getLogger(__name__)

# Numbers only, so a log line can never hold the database URL.
STAT_NAMES = ("pool_size", "pool_available", "requests_waiting", "connections_errors")


# Recycle connections before a pooler or firewall drops them.
MAX_LIFETIME_S, MAX_IDLE_S = 600, 120


def open_pool() -> ConnectionPool | None:
    """Open the pool if DATABASE_URL is set. Does not block on the database."""
    global _pool
    url = get_settings().database_url
    if _pool is None and url and url.get_secret_value():
        _pool = ConnectionPool(
            url.get_secret_value(),
            min_size=1,
            max_size=5,
            max_lifetime=MAX_LIFETIME_S,
            max_idle=MAX_IDLE_S,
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


def _live_connection(pool: ConnectionPool) -> Connection:
    """A connection that has just answered. This costs one round trip.

    The pool's own `check` option sleeps 1, 2, 4... seconds after each dead
    connection, so a pool full of them would time out. Here a dead one is
    handed back, which makes the pool replace it, and the next is tried at once.
    """
    for attempts_left in range(pool.max_size, -1, -1):
        conn = pool.getconn()
        try:
            ConnectionPool.check_connection(conn)
            return conn
        except OperationalError as exc:
            conn.close()
            pool.putconn(conn)
            if not attempts_left:
                raise
            logger.warning("replaced a dead database connection after %s", type(exc).__name__)
        except BaseException:
            pool.putconn(conn)
            raise


@contextmanager
def connection() -> Iterator[Connection]:
    """A checked connection. A pool timeout is logged, without secrets."""
    pool = get_pool()
    try:
        conn = _live_connection(pool)
    except PoolTimeout:
        stats = pool.get_stats()
        logger.error("database pool timeout: %s",
                     " ".join(f"{n}={stats.get(n, 0)}" for n in STAT_NAMES))
        raise
    try:
        yield conn
    finally:
        pool.putconn(conn)


def close_pool() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None
