"""Adapter for a text chat endpoint over HTTP (FR-1, FR-17, FR-30).

The test key is read from an environment variable, sent only in the
Authorization header, and removed from everything this adapter returns.
"""

import asyncio
import random
import re
import time
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urljoin

import httpx

from app.adapters.base import Adapter, AdapterResponse
from app.config import get_secret

# case_input key -> request field, and result part -> dotted path in the reply.
DEFAULT_REQUEST_MAP = {"message": "message", "language": "language"}
DEFAULT_RESPONSE_MAP = {"reply": "reply", "debug": "debug"}

# Only test keys may be sent to an app. Without this, an app record could name
# DATABASE_URL or a provider key and have it posted to its endpoint.
_ALLOWED_ENV_VAR = re.compile(r"^(QE_API_KEY|[A-Z][A-Z0-9_]*_TEST_KEY)$")

REDACTED = "[REDACTED]"

# Rate limits and cold starts (FR-30): warm the app up, then try again.
WARM_UP_STATUSES = (429, 502, 503, 504)
MAX_DELAY_S = 30.0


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


def _scrub(value: Any, secret: str) -> Any:
    """Remove the secret, and NUL characters that Postgres cannot store."""
    if isinstance(value, str):
        if secret:
            value = value.replace(secret, REDACTED)
        return value.replace("\x00", "")
    if isinstance(value, dict):
        return {_scrub(k, secret): _scrub(v, secret) for k, v in value.items()}
    if isinstance(value, list):
        return [_scrub(v, secret) for v in value]
    return value


def _lookup(data: Any, path: str) -> Any:
    for part in path.split("."):
        if isinstance(data, list) and part.isdigit() and int(part) < len(data):
            data = data[int(part)]
        elif isinstance(data, dict):
            data = data.get(part)
        else:
            return None
    return data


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
    ):
        self.endpoint_url = endpoint_url
        self.health_url = health_url or urljoin(endpoint_url, "/health")
        self.auth_env_var = check_auth_env_var(auth_env_var)
        self.request_map = request_map or DEFAULT_REQUEST_MAP
        self.response_map = {**DEFAULT_RESPONSE_MAP, **(response_map or {})}
        self.timeout_s = timeout_s
        self.max_retries, self.backoff_s = max_retries, backoff_s
        self._sleep = sleep
        self._slots = asyncio.Semaphore(max_concurrency)
        # Redirects stay off so the key is never forwarded to another address.
        self._client = httpx.AsyncClient(
            transport=transport, timeout=timeout_s, follow_redirects=False
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def send(self, case_input: dict) -> AdapterResponse:
        key = get_secret(self.auth_env_var)
        if not key:
            return AdapterResponse(error=f"{self.auth_env_var} is not set")
        body = {field: case_input.get(k) for k, field in self.request_map.items()}
        async with self._slots:
            tries, warmed = 0, False
            while True:
                tries += 1
                response, kind, asked = await self._attempt(body, key)
                # Other 5xx errors get two retries and no warm-up.
                limit = {"warm": self.max_retries, "server": min(2, self.max_retries)}
                if tries > limit.get(kind, 0):
                    break
                if kind == "warm" and not warmed:
                    await self._warm_up()
                    warmed = True
                delay = self.backoff_s * 2 ** (tries - 1) * (1 + random.random() / 2)
                await self._sleep(min(max(delay, asked or 0.0), MAX_DELAY_S))
        response.tries = tries
        response.text = _scrub(response.text, key)
        response.raw = _scrub(response.raw, key)
        response.debug = _scrub(response.debug, key)
        response.error = _scrub(response.error, key)
        return response

    async def _post(self, body: dict, key: str) -> httpx.Response:
        """One POST with a deadline on the whole exchange, not just each read."""
        task = asyncio.ensure_future(
            self._client.post(
                self.endpoint_url,
                json=body,
                headers={"Authorization": f"Bearer {key}"},
            )
        )
        done, _ = await asyncio.wait({task}, timeout=self.timeout_s)
        if not done:
            task.cancel()
            task.add_done_callback(lambda t: t.cancelled() or t.exception())
            raise TimeoutError
        return task.result()

    async def _warm_up(self) -> None:
        """One GET, without the key, to wake a sleeping app. The result is ignored."""
        try:
            await asyncio.wait_for(self._client.get(self.health_url), self.timeout_s)
        except Exception:
            pass

    async def _attempt(
        self, body: dict, key: str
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
            response = await self._post(body, key)
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadError,
                httpx.WriteError, httpx.RemoteProtocolError) as exc:
            return outcome(error=f"connection error: {type(exc).__name__}"), "warm", None
        except (TimeoutError, httpx.TimeoutException):
            return outcome(error=f"timeout after {self.timeout_s:g}s"), None, None
        except Exception as exc:
            return outcome(error=f"request failed: {type(exc).__name__}"), None, None

        status = response.status_code
        try:
            data = response.json()
        except ValueError:
            data = None
        raw = data if isinstance(data, dict) else {"body": response.text[:10_000]}
        if status != 200:
            kind = "warm" if status in WARM_UP_STATUSES else "server" if status >= 500 else None
            asked = _retry_after(response.headers.get("retry-after"))
            return outcome(raw=raw, error=f"HTTP {status}"), kind, asked
        reply = _lookup(data, self.response_map["reply"])
        if not isinstance(reply, str):
            return outcome(raw=raw, error="reply field missing in response"), None, None
        debug = _lookup(data, self.response_map["debug"])
        return outcome(
            text=reply, raw=raw, debug=debug if isinstance(debug, dict) else {}
        ), None, None
