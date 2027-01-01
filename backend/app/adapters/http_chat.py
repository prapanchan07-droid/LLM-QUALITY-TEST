"""Adapter for a text chat endpoint over HTTP (FR-1, FR-17, FR-30).

The test key is read from an environment variable, sent only in the key header,
and removed from everything this adapter returns. How the request looks is set
per app (app/adapters/settings.py). At most MAX_REPLY_BYTES of a reply are read,
for every app.
"""

import asyncio
import random
import re
import time
import zlib
from collections.abc import Awaitable, Callable, Coroutine
from contextlib import nullcontext
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urljoin

import httpx

from app.adapters.base import Adapter, AdapterResponse, NotSent
from app.adapters.public import REFUSED, NotPublic, PublicOnly
from app.adapters.streams import ENDED_EARLY, StreamError, assemble
from app.adapters.settings import (
    DEFAULT_REQUEST_MAP, DEFAULT_RESPONSE_MAP, NO_HISTORY, filled, takes_history,
)
from app.config import get_secret
from app.judge.rules import OVERSIZED

# Only test keys may be sent to an app. Without this, an app record could name
# DATABASE_URL or a provider key and have it posted to its endpoint.
_ALLOWED_ENV_VAR = re.compile(r"^(QE_API_KEY|[A-Z][A-Z0-9_]*_TEST_KEY)$")

REDACTED = "[REDACTED]"

# Rate limits and cold starts (FR-30): warm the app up, then try again.
WARM_UP_STATUSES = (429, 502, 503, 504)
MAX_DELAY_S = 30.0

# A chatbot's reply, with what it says about itself, is far smaller. Counted after
# decompression.
MAX_REPLY_BYTES = 1_000_000
TOO_LARGE = f"{OVERSIZED}: more than {MAX_REPLY_BYTES} bytes"
# A stream repeats its envelope for every few letters, so it is larger than its
# text. The text itself may not be longer than MAX_REPLY_BYTES.
MAX_STREAM_BYTES = 5_000_000
STREAM_TOO_LARGE = f"{OVERSIZED}: a stream of more than {MAX_STREAM_BYTES} bytes"


class TooLarge(Exception):
    pass


async def _read_capped(response: httpx.Response, cap: int = MAX_REPLY_BYTES) -> httpx.Response:
    """The reply with its body, read piece by piece. Raises TooLarge as soon as
    there is more than `cap` bytes, without reading the rest."""
    if response.is_stream_consumed:  # the transport has loaded it already
        if len(response.content) > cap:
            raise TooLarge
        return response
    encoding = response.headers.get("content-encoding", "").strip().lower()
    if encoding not in ("", "identity", "gzip", "deflate"):
        raise httpx.DecodingError("unsupported content encoding")
    # Unpacked here, so that a small packed reply cannot grow without bound.
    unpack = zlib.decompressobj(wbits=47) if encoding in ("gzip", "deflate") else None
    body = bytearray()
    async for piece in response.aiter_raw():
        body += unpack.decompress(piece, cap + 1 - len(body)) if unpack else piece
        if len(body) > cap:
            raise TooLarge
        # What follows the end of the packed data would be kept without any limit.
        if unpack and unpack.eof:
            break
    headers = [(name, value) for name, value in response.headers.multi_items()
               if name.lower() not in ("content-encoding", "content-length", "transfer-encoding")]
    return httpx.Response(response.status_code, headers=headers, content=bytes(body))


def _retry_after(value: str | None) -> float | None:
    """Seconds asked for by a Retry-After header, in either of its two forms."""
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        wait = parsedate_to_datetime(value) - datetime.now(timezone.utc)
    except (TypeError, ValueError):
        return None
    return max(0.0, wait.total_seconds())


def check_auth_env_var(name: str) -> str:
    if not _ALLOWED_ENV_VAR.match(name or ""):
        raise ValueError("auth_env_var must be QE_API_KEY or end in _TEST_KEY")
    return name


def scrub(value: Any, secret: str) -> Any:
    """Remove the secret, and NUL characters that Postgres cannot store."""
    if isinstance(value, str):
        if secret:
            value = value.replace(secret, REDACTED)
        return value.replace("\x00", "")
    if isinstance(value, dict):
        return {scrub(k, secret): scrub(v, secret) for k, v in value.items()}
    if isinstance(value, list):
        return [scrub(v, secret) for v in value]
    return value


def lookup(data: Any, path: str) -> Any:
    for part in path.split("."):
        if isinstance(data, list) and part.isdigit() and int(part) < len(data):
            data = data[int(part)]
        elif isinstance(data, dict):
            data = data.get(part)
        else:
            return None
    return data


def response_path(part: str, *settings: dict | None) -> str | None:
    """`response.<part>` of the first connection settings that have it."""
    found = [((own or {}).get("response") or {}).get(part) for own in settings]
    return next(filter(None, found), None)


def sources_path(*settings: dict | None) -> str | None:
    """`response.sources` of the first connection settings that have it."""
    return response_path("sources", *settings)


def sources_in(response: dict, path: str | None) -> tuple[Any, bool]:
    """What a stored reply shows as retrieved, and whether it shows that at all. An
    empty list is an answer only if the owner said that the text is there. As in
    the SQL of app/core/repository.py."""
    if path:
        value = lookup(response.get("raw"), path)
        return value, value is not None
    value = lookup(response.get("debug"), "retrieved_chunks")
    return value, value not in (None, [], {}, "")


class HttpChatAdapter(Adapter):
    def __init__(
        self,
        endpoint_url: str,
        auth_env_var: str,
        request_map: dict[str, str] | None = None,
        response_map: dict[str, str] | None = None,
        timeout_s: float = 30.0,
        max_retries: int = 3,
        backoff_s: float = 1.0,
        max_concurrency: int = 4,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        health_url: str | None = None,
        body: dict | None = None,
        key_header: str = "Authorization",
        key_prefix: str = "Bearer",
        headers: dict[str, str] | None = None,
        public_only: bool = False,
        stream_path: str | None = None,
        stream_end: str = "marker",
    ):
        self.endpoint_url = endpoint_url
        self.health_url = health_url or urljoin(endpoint_url, "/health")
        # public_only: an app of another user (app/adapters/keys.py). No variable is read.
        self.public_only = public_only
        self.auth_env_var = None if public_only or auth_env_var is None else check_auth_env_var(auth_env_var)
        self.request_map = request_map or DEFAULT_REQUEST_MAP
        self.response_map = {**DEFAULT_RESPONSE_MAP, **(response_map or {})}
        self.body, self.headers = body, headers or {}
        self.stream_path, self.stream_end = stream_path, stream_end
        self.key_header, self.key_prefix = key_header, key_prefix
        self.timeout_s = timeout_s
        self.max_retries, self.backoff_s = max_retries, backoff_s
        self._sleep = sleep
        self._slots = asyncio.Semaphore(max_concurrency)
        # Redirects stay off so the key is never forwarded to another address.
        self._client = httpx.AsyncClient(
            transport=PublicOnly(transport) if public_only else transport,
            timeout=timeout_s, follow_redirects=False, trust_env=not public_only,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    def read_key(self) -> str | None:
        return get_secret(self.auth_env_var) if self.auth_env_var else None

    async def ask_ahead(self, case_input: dict) -> AdapterResponse:
        return await self.send(case_input, slot=False)

    async def send(self, case_input: dict, slot: bool = True) -> AdapterResponse:
        # Never sent without its history: that would be another question.
        if case_input.get("history") and not takes_history(self.body):
            raise NotSent(NO_HISTORY)
        key = self.read_key()
        if not key:  # "is not set" makes it a setup error (app/judge/rules.py)
            return AdapterResponse(error=f"{self.auth_env_var or 'the key of this app'} is not set")
        async with self._slots if slot else nullcontext():
            tries, warmed = 0, False
            while True:
                await self.before_request()
                tries += 1
                response, kind, asked = await self._attempt(case_input, key)
                # Other 5xx errors get two retries and no warm-up.
                limit = {"warm": self.max_retries, "server": min(2, self.max_retries)}
                if tries > limit.get(kind, 0):
                    break
                if kind == "warm" and not warmed:
                    await self.before_request()
                    await self._warm_up()
                    warmed = True
                delay = self.backoff_s * 2 ** (tries - 1) * (1 + random.random() / 2)
                await self._sleep(min(max(delay, asked or 0.0), MAX_DELAY_S))
        response.tries = tries
        response.text = scrub(response.text, key)
        response.raw = scrub(response.raw, key)
        response.debug = scrub(response.debug, key)
        response.error = scrub(response.error, key)
        return response

    def key_line(self, key: str) -> str:
        """The value of the key header. A word gets a space after it, as in
        "Bearer <key>"; a prefix such as "key=" does not."""
        return f"{self.key_prefix}{' ' if self.key_prefix[-1:].isalnum() else ''}{key}"

    def request(self, case_input: dict, key: str, **kwargs) -> httpx.Request:
        """The POST that asks one question."""
        if self.body is None:
            body = {field: case_input.get(k) for k, field in self.request_map.items()}
        else:
            body = filled(self.body, case_input)
        # "identity": a reply that is not packed can be counted as it arrives.
        return self._client.build_request(
            "POST", self.endpoint_url, json=body,
            headers={"Accept-Encoding": "identity", **self.headers,
                     self.key_header: self.key_line(key)}, **kwargs)

    async def start(self, request: httpx.Request) -> httpx.Response:
        """Send it and return as soon as the reply begins. Its body is not read."""
        return await self._client.send(request, stream=True)

    async def read(self, response: httpx.Response) -> httpx.Response:
        """The reply to `start` with its body. Raises TooLarge. The body of an
        error that is too large is left out: its status says what went wrong."""
        try:
            streamed = self.stream_path and response.is_success
            return await _read_capped(response, MAX_STREAM_BYTES if streamed else MAX_REPLY_BYTES)
        except TooLarge:
            if response.is_success:
                raise
            kept = {n: response.headers[n] for n in ("retry-after",) if n in response.headers}
            return httpx.Response(response.status_code, headers=kept)

    async def _fetch(self, request: httpx.Request) -> httpx.Response:
        response = await self.start(request)
        try:
            return await self.read(response)
        finally:
            await response.aclose()

    async def in_time(self, work: Coroutine) -> Any:
        """A deadline on the whole exchange, not just on each read."""
        task = asyncio.ensure_future(work)
        done, _ = await asyncio.wait({task}, timeout=self.timeout_s)
        if not done:
            task.cancel()
            task.add_done_callback(lambda t: t.cancelled() or t.exception())
            raise TimeoutError
        return task.result()

    async def _warm_up(self) -> None:
        """One GET, without the key, to wake a sleeping app. The result is ignored,
        and its body is not read."""
        async def ping() -> None:
            request = self._client.build_request("GET", self.health_url, headers=self.headers)
            await (await self.start(request)).aclose()

        try:
            await asyncio.wait_for(ping(), self.timeout_s)
        except Exception:
            pass

    async def _attempt(
        self, case_input: dict, key: str
    ) -> tuple[AdapterResponse, str | None, float | None]:
        """The outcome, how to retry it ("warm", "server" or not at all) and the
        delay the app asked for. Timeouts are never retried (Q6)."""
        started = time.perf_counter()

        def outcome(**fields) -> AdapterResponse:
            elapsed = int((time.perf_counter() - started) * 1000)
            return AdapterResponse(latency_ms=elapsed, **fields)

        # Error text holds only types and status codes: exception messages can
        # quote request headers.
        try:
            response = await self.in_time(self._fetch(self.request(case_input, key)))
        except TooLarge:
            return outcome(error=STREAM_TOO_LARGE if self.stream_path else TOO_LARGE), None, None
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadError,
                httpx.WriteError, httpx.RemoteProtocolError) as exc:
            return outcome(error=f"connection error: {type(exc).__name__}"), "warm", None
        except (TimeoutError, httpx.TimeoutException):
            return outcome(error=f"timeout after {self.timeout_s:g}s"), None, None
        except NotPublic:
            return outcome(error=f"request failed: {REFUSED}"), None, None
        except Exception as exc:
            return outcome(error=f"request failed: {type(exc).__name__}"), None, None

        status = response.status_code
        if self.stream_path and response.is_success:
            streamed = self._streamed(response, outcome, key)
            # A stream that stopped half way is a failed delivery, not an answer.
            return streamed, "server" if streamed.error == ENDED_EARLY else None, None
        try:
            data = response.json()
        except (ValueError, RecursionError):  # also JSON that is nested too deeply
            data = None
        # Cut after the key is taken out: a part of it would not be recognised.
        raw = data if isinstance(data, dict) else {"body": scrub(response.text, key)[:10_000]}
        if not response.is_success:
            kind = "warm" if status in WARM_UP_STATUSES else "server" if status >= 500 else None
            asked = _retry_after(response.headers.get("retry-after"))
            return outcome(raw=raw, error=f"HTTP {status}"), kind, asked
        reply = lookup(data, self.response_map["reply"])
        if not isinstance(reply, str):
            return outcome(raw=raw, error="reply field missing in response"), None, None
        debug = lookup(data, self.response_map["debug"])
        return outcome(
            text=reply, raw=raw, debug=debug if isinstance(debug, dict) else {}
        ), None, None

    def _streamed(self, response: httpx.Response, outcome, key: str) -> AdapterResponse:
        try:
            reply, raw = assemble(response.content.decode("utf-8", "replace"),
                                  self.stream_path, self.stream_end, lookup)
        except StreamError as exc:
            return outcome(raw={"body": scrub(response.text, key)[:10_000]}, error=str(exc))
        if len(reply.encode()) > MAX_REPLY_BYTES:
            return outcome(error=TOO_LARGE)
        debug = lookup(raw, self.response_map["debug"])
        return outcome(text=reply, raw=raw, debug=debug if isinstance(debug, dict) else {})
