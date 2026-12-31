"""PostgreSQL connection pool.

Connections are in autocommit mode: a single statement costs one round trip
instead of three (begin, statement, commit). Anything that needs several
statements to succeed together must use `conn.transaction()`.

Statements are cancelled after STATEMENT_TIMEOUT_MS. Supabase's transaction
pooler ignores the startup option for this, and a session-level SET would leak
to other clients, so the value is set for each transaction with
`set_config(..., true)`, sent in the same round trip as the statement.

The server cannot cancel anything if the network goes silent, so this side also
stops waiting: PING_TIMEOUT_S for the liveness check, REPLY_TIMEOUT_S for a
statement, and CONNECTION_WAIT_S in all to get a working connection.
"""

import logging
import re
import time
from collections.abc import Iterator
from contextlib import contextmanager

from psycopg import Connection, Cursor, OperationalError, ProgrammingError
from psycopg.conninfo import conninfo_to_dict
from psycopg.pq import PipelineStatus, TransactionStatus
from psycopg_pool import ConnectionPool, PoolTimeout

from app.config import get_settings

_pool: ConnectionPool | None = None
logger = logging.getLogger(__name__)

# Numbers only, so a log line can never hold the database URL.
STAT_NAMES = ("pool_size", "pool_available", "requests_waiting", "connections_errors")


# Recycle connections before a pooler or firewall drops them.
MAX_LIFETIME_S, MAX_IDLE_S = 600, 120
CONNECT_TIMEOUT_S, STATEMENT_TIMEOUT_MS = 10, 30_000
# Longer than the statement timeout, so that the server's own answer comes first.
PING_TIMEOUT_S, REPLY_TIMEOUT_S = 3, 35
# Under the 30 s after which our clients give up: they should see the 503.
CONNECTION_WAIT_S = 20
# Notice a connection whose other end has silently gone.
KEEPALIVES = {"keepalives": 1, "keepalives_idle": 10, "keepalives_interval": 5,
              "keepalives_count": 3}


BAD_URL = ("DATABASE_URL cannot be read, so the database is not used. In the password, percent-encode "
           "a space as %20, % as %25, @ as %40 and / as %2F")


def url_problem(url: str) -> str | None:
    """Why this database address cannot work, without quoting it. libpq's own
    message would, password and all, and the pool writes that message to the log."""
    before = re.match(r"postgres(?:ql)?://(.*)@", url, re.DOTALL)  # greedy: up to the last @
    if before and re.search(r"[\s@/]|%(?![0-9A-Fa-f]{2})", before[1]):
        return BAD_URL
    try:
        conninfo_to_dict(url)
    except ProgrammingError:
        return BAD_URL
    return None


class NoAnswer(OperationalError):
    """The database did not reply in time. The connection has been closed."""


def _limit_statements(conn: Connection) -> None:
    # A plain cursor: the timed one would call back in here.
    Cursor(conn).execute("select set_config('statement_timeout', %s, true)",
                         (str(STATEMENT_TIMEOUT_MS),))


def _idle(conn: Connection) -> bool:
    """Outside any transaction and pipeline."""
    return (conn.info.pipeline_status == PipelineStatus.OFF
            and conn.info.transaction_status == TransactionStatus.IDLE)


class TimedCursor(Cursor):
    def execute(self, query, params=None, **kwargs):
        conn = self.connection
        if not query or not _idle(conn):  # empty: the liveness ping
            return super().execute(query, params, **kwargs)
        with conn.pipeline():  # one implicit transaction with the limit
            super().execute(query, params, **kwargs)
        return self


class TimedConnection(Connection):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.cursor_factory = TimedCursor
        self.reply_timeout_s = REPLY_TIMEOUT_S

    def wait(self, gen, *args, **kwargs):
        """Every round trip passes here."""
        limit = kwargs.setdefault("timeout", self.reply_timeout_s)
        started = time.monotonic()
        try:
            return super().wait(gen, *args, **kwargs)
        except OperationalError as exc:
            if self.closed or limit is None or time.monotonic() - started < limit:
                raise
            self.close()  # a late reply must not be taken for the next one
            raise NoAnswer(f"no reply within {limit} s") from exc

    def ping(self) -> None:
        self.reply_timeout_s = PING_TIMEOUT_S
        try:
            ConnectionPool.check_connection(self)
        finally:
            self.reply_timeout_s = REPLY_TIMEOUT_S

    @contextmanager
    def pipeline(self):
        first = _idle(self)
        with super().pipeline() as pipeline:
            if first:
                _limit_statements(self)
            yield pipeline

    @contextmanager
    def transaction(self, *args, **kwargs):
        outermost = self.info.transaction_status == TransactionStatus.IDLE
        with super().transaction(*args, **kwargs) as transaction:
            if outermost:
                _limit_statements(self)
            yield transaction


def open_pool() -> ConnectionPool | None:
    """Open the pool if DATABASE_URL is set. Does not block on the database."""
    global _pool
    url = get_settings().database_url
    if _pool is None and url and url.get_secret_value():
        if problem := url_problem(url.get_secret_value()):
            logger.error(problem)
            return None
        _pool = ConnectionPool(
            url.get_secret_value(),
            connection_class=TimedConnection,
            min_size=1,
            max_size=5,
            max_lifetime=MAX_LIFETIME_S,
            max_idle=MAX_IDLE_S,
            # Supabase's transaction pooler does not support prepared statements.
            kwargs={"prepare_threshold": None, "autocommit": True,
                    "connect_timeout": CONNECT_TIMEOUT_S, **KEEPALIVES},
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
    deadline = time.monotonic() + CONNECTION_WAIT_S
    for attempts_left in range(pool.max_size, -1, -1):
        conn = pool.getconn(timeout=max(0.1, deadline - time.monotonic()))
        try:
            conn.ping()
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
