"""How many messages an app still gets today, and how fast (T17).

The count is kept in the database, so that all servers and the command line
share it. Every request to an app is claimed before it is sent: questions,
retries, the warm-up, the checks while a suite is made, the connection test. A
day is a UTC day.

A user who is not the operator has one limit more (T36): all their apps together
take at most USER_DAILY_LIMIT messages a day.
"""

import asyncio
import ipaddress
import logging
import time
from collections import deque
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from psycopg_pool import PoolTimeout

from app.adapters.base import Adapter, NotSent
from app.adapters.keys import restricted, stored_key
from app.adapters.settings import connection
from app.core.repository import NotCounted, Repository
from app.core.user_limits import DAILY_MESSAGES, daily_messages

logger = logging.getLogger(__name__)

DEFAULT_DAILY_LIMIT = 100
# For other users: the most that all their apps take in a day, and the limit of an
# app that names none. `daily_messages()` is the setting of this server.
USER_DAILY_LIMIT = DAILY_MESSAGES
# The requests of a minute are spread over a little more than one, because the
# app sees them with varying delays.
PACE_SECONDS = 62.0
# A database that is away for some minutes does not stop a job (T92): the waits
# before each try to count. Only a try that certainly counted nothing is
# repeated, so that no message is counted twice.
COUNT_WAITS_S = (0, 2, 5, 15, 30, 60, 60)
COUNT_WAITS_NOW_S = (0, 0)  # for a request that somebody is waiting for


def is_local(url: str) -> bool:
    """On this machine: localhost or a loopback address."""
    host = urlsplit(url).hostname or ""
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host == "localhost" or host.endswith(".localhost")


def default_limit(app: dict) -> int | None:
    if restricted(app):
        return daily_messages()
    return None if is_local(app["endpoint_url"]) else DEFAULT_DAILY_LIMIT


def limits(repo: Repository, app: dict) -> dict:
    """`daily_limit` None: there is none."""
    limit = app.get("daily_limit")
    limit = default_limit(app) if limit is None else limit
    sent = repo.messages_today(str(app["id"]))
    if restricted(app):
        limit = min(limit, daily_messages())
        of_all = daily_messages() - repo.messages_today_of(str(app["owner_id"]))
        left = max(0, min(limit - sent, of_all))
    else:
        left = None if limit is None else max(0, limit - sent)
    return {"daily_limit": limit, "sent_today": sent, "left_today": left}


def seconds_between(app: dict) -> float:
    per_minute = connection(app).requests_per_minute
    return PACE_SECONDS / per_minute if per_minute else 0.0


def estimate(repo: Repository, app: dict, messages: int) -> dict:
    """What sending so many messages would mean today. Nothing is sent."""
    own, gap = limits(repo, app), seconds_between(app)
    return {
        "messages": messages, **own,
        "fits_today": own["left_today"] is None or messages <= own["left_today"],
        "minutes_at_least": round(max(0, messages - 1) * gap / 60, 1) if gap else None,
    }


class Allowance:
    """The requests of one job."""

    def __init__(self, repo: Repository, app: dict,
                 sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
                 clock: Callable[[], float] = time.monotonic,
                 waits: tuple[float, ...] | None = None):
        self.repo, self.app_id = repo, str(app["id"])
        self._waits = waits
        self._default, self._gap = default_limit(app), seconds_between(app)
        self._owner = ({"owner_id": str(app["owner_id"]), "owner_limit": daily_messages()}
                       if restricted(app) else {})
        # Nothing to ask the database for: such an app is counted when the job ends.
        self._free = self._default is None and app.get("daily_limit") is None and not self._gap
        self._uncounted = 0
        self._sleep, self._clock = sleep, clock
        self._lock, self._waiting = asyncio.Lock(), 0
        self._turns: deque[float] = deque()  # when each claimed request may be sent
        self._stopped: str | None = None

    async def take(self) -> None:
        """Wait until one more request may be sent. Raises NotSent if none may."""
        if self._free:
            self._uncounted += 1
            return
        self._waiting += 1
        try:
            async with self._lock:
                if not self._turns and not self._stopped:
                    await self._claim(self._waiting)  # one statement for all who wait
                if not self._turns:
                    raise NotSent(self._stopped)
                turn = self._turns.popleft()
        finally:
            self._waiting -= 1
        wait = turn - self._clock()
        if wait > 0:
            await self._sleep(wait)

    async def _claim(self, wanted: int) -> None:
        waits = COUNT_WAITS_S if self._waits is None else self._waits
        for number, wait in enumerate(waits, 1):
            if wait:
                await self._sleep(wait)
            try:
                got = await asyncio.to_thread(self._ask, wanted)
                break
            except Exception as exc:  # not counted as far as is known, so not sent
                why = type(exc.__cause__ if isinstance(exc, NotCounted) and exc.__cause__ else exc).__name__
                nothing_counted = isinstance(exc, (PoolTimeout, NotCounted))
                if nothing_counted and number < len(waits):
                    logger.warning("app %s: could not count its messages (try %d): %s", self.app_id, number, why)
                    continue
                logger.error("app %s: could not count its messages: %s", self.app_id, why)
                self._stopped = (f"stopped: the database could not count the messages "
                                 f"({why}), so the rest was not sent")
                return
        if got is None:
            self._stopped = "stopped: the app was deleted"
            return
        first = self._clock() + got["wait_s"]
        self._turns.extend(first + i * self._gap for i in range(got["granted"]))
        if got["granted"] < wanted:
            self._stopped = (
                f"daily message limit reached: {got['sent']} of {got['limit']} messages to this app "
                "were sent today, and the rest was not sent. The next day begins at 00:00 UTC. The "
                "limit is daily_limit in the app's connection settings")
            if self._owner:
                self._stopped += f". All your apps together take at most {daily_messages()} messages a day"

    def _ask(self, wanted: int) -> dict | None:
        return self.repo.claim_messages(self.app_id, wanted, self._default, self._gap, **self._owner)

    async def close(self) -> None:
        if not self._uncounted:
            return
        for last in (False, True):
            try:
                await asyncio.to_thread(self.repo.add_messages, self.app_id, self._uncounted)
                return
            except Exception as exc:  # there is no limit that could be missed
                if not last and isinstance(exc, (PoolTimeout, NotCounted)):
                    continue
                logger.warning("app %s: %d messages not counted: %s",
                               self.app_id, self._uncounted, type(exc).__name__)
                return


@asynccontextmanager
async def counted(repo: Repository, app: dict, factory: Callable[[dict], Adapter],
                  waits: tuple[float, ...] | None = None) -> AsyncIterator[Adapter]:
    """An adapter whose requests are counted, spaced and limited."""
    adapter = factory(app)
    key = await asyncio.to_thread(stored_key, repo, app)  # once for the whole job
    if key:
        adapter.read_key = lambda: key
    allowance = Allowance(repo, app, waits=waits)
    adapter.before_request = allowance.take
    try:
        yield adapter
    finally:
        await adapter.aclose()
        await allowance.close()
