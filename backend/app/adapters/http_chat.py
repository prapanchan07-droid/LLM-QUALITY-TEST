"""Adapter for a text chat endpoint over HTTP (FR-1, FR-17, FR-30).

The test key is read from an environment variable, sent only in the
Authorization header, and removed from everything this adapter returns.
"""

import asyncio
import re
import time
from collections.abc import Awaitable, Callable
from typing import Any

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
        max_retries: int = 2,
        backoff_s: float = 1.0,
        max_concurrency: int = 4,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ):
        self.endpoint_url = endpoint_url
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
            for attempt in range(self.max_retries + 1):
                response, retry = await self._attempt(body, key)
                if not retry or attempt == self.max_retries:
                    break
                await self._sleep(self.backoff_s * 2**attempt)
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

    async def _attempt(self, body: dict, key: str) -> tuple[AdapterResponse, bool]:
        """Return the outcome and whether it is worth retrying."""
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
            return outcome(error=f"connection error: {type(exc).__name__}"), True
        except (TimeoutError, httpx.TimeoutException):
            return outcome(error=f"timeout after {self.timeout_s:g}s"), False
        except Exception as exc:
            return outcome(error=f"request failed: {type(exc).__name__}"), False

        status = response.status_code
        try:
            data = response.json()
        except ValueError:
            data = None
        raw = data if isinstance(data, dict) else {"body": response.text[:10_000]}
        if status != 200:
            return outcome(raw=raw, error=f"HTTP {status}"), status >= 500
        reply = _lookup(data, self.response_map["reply"])
        if not isinstance(reply, str):
            return outcome(raw=raw, error="reply field missing in response"), False
        debug = _lookup(data, self.response_map["debug"])
        return outcome(
            text=reply, raw=raw, debug=debug if isinstance(debug, dict) else {}
        ), False
