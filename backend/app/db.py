"""PostgreSQL connection pool."""

from psycopg_pool import ConnectionPool

from app.config import get_settings

_pool: ConnectionPool | None = None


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
            kwargs={"prepare_threshold": None},
            open=False,
        )
        _pool.open(wait=False)
    return _pool


def get_pool() -> ConnectionPool:
    pool = open_pool()
    if pool is None:
        raise RuntimeError("DATABASE_URL is not set")
    return pool


def close_pool() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None
