"""Who is calling. Every path except /health is checked here.

Without sign-in (QE_SUPABASE_URL is empty) the API serves this computer only,
so a hosted copy cannot be left open by mistake. QE_ADMIN_KEY, if set, is
needed as well. There is one caller, and nothing has an owner.

With sign-in, a request needs a Supabase access token, or the admin key, which
is the operator's own account (QE_OPERATOR_ID). Supabase keeps the passwords:
we only check the signature of its token. What a caller may reach is decided in
app/api/access.py. Keys and tokens are never logged.
"""

import asyncio
import hmac
import logging
import threading
import time
import uuid
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx
import jwt
from fastapi import Request
from starlette.responses import JSONResponse

from app.config import get_secret, operator_id
from app.core.repository import Scope

logger = logging.getLogger(__name__)

PUBLIC_PATHS = ("/health",)
# A request with one of these came through a proxy or a tunnel.
FORWARDED = (b"forwarded", b"x-forwarded-for", b"x-forwarded-host", b"x-real-ip", b"cf-connecting-ip")
THIS_COMPUTER = ("localhost", "127.0.0.1", "[::1]")


@dataclass(frozen=True)
class Caller:
    user_id: str | None  # None without sign-in
    operator: bool  # runs the platform: may use the AI features, and sees what has no owner

    @property
    def scope(self) -> Scope | None:
        """What a list may show. None: everything."""
        return None if self.user_id is None else Scope(self.user_id, self.operator)

    def owns(self, owner_id: str | None) -> bool:
        return self.operator if owner_id is None else owner_id == self.user_id


LOCAL = Caller(None, True)  # the only caller without sign-in


def current_caller(request: Request) -> Caller:
    return request.state.caller  # set by AuthMiddleware


def _uuid(text: str | None) -> str | None:
    try:
        return str(uuid.UUID(text)) if text else None
    except ValueError:
        return None


def admin_key() -> str | None:
    return get_secret("QE_ADMIN_KEY")


def supabase_url() -> str:
    return (get_secret("QE_SUPABASE_URL") or "").strip().rstrip("/")


def is_loopback(host: str | None) -> bool:
    return host in ("127.0.0.1", "::1", "::ffff:127.0.0.1")


def from_this_computer(host: str | None, headers: dict[bytes, bytes]) -> bool:
    """Sent from this computer to this computer. A proxy or a tunnel on this
    machine also connects from loopback, but it names another host or says that
    it forwards. One that does neither cannot be told apart."""
    if not is_loopback(host) or any(name in headers for name in FORWARDED):
        return False
    name = headers.get(b"host", b"").decode("latin-1").lower()
    if not name.endswith("]"):  # without the port
        name = name.rsplit(":", 1)[0]
    return name in THIS_COMPUTER


def from_this_computers_page(origin: bytes) -> bool:
    """A browser names the page that sends a request in Origin. Another website
    can send a POST to this computer: it cannot read the answer, but it must not
    start anything either."""
    try:
        parts = urlsplit(origin.decode("latin-1"))
        return parts.scheme in ("http", "https") and parts.hostname in ("localhost", "127.0.0.1", "::1")
    except ValueError:
        return False


def warn_if_open() -> None:
    if not admin_key():
        logger.warning("QE_ADMIN_KEY is empty: only loopback clients are accepted")
    if supabase_url() and not operator_id():
        logger.warning("sign-in is on and QE_OPERATOR_ID is empty or not an id: the admin key is "
                       "refused, and nobody can reach what has no owner")


# Supabase's public keys, by key id. A new key is fetched when a token names one
# that is not known, at most once a minute, so made-up ids cannot cause a flood.
_keys: dict = {}
_fetched: tuple[str, float] = ("", 0.0)
_read_at = 0.0  # when the keys were last read
KEEP_KEYS_S = 3600  # for how long they stay good while they cannot be read again
_lock = threading.Lock()


def fetch_keys(url: str) -> dict:
    response = httpx.get(f"{url}/auth/v1/.well-known/jwks.json", timeout=5)
    response.raise_for_status()
    return response.json()


def _public_key(url: str, key_id: str | None):
    global _keys, _fetched, _read_at
    with _lock:
        now = time.monotonic()
        # _fetched is the last attempt, _read_at the last success. Never two attempts within a minute.
        if _fetched[0] != url or (now - _fetched[1] > 60 and (key_id not in _keys or now - _read_at > 600)):
            if _fetched[0] != url:
                _keys = {}
            _fetched = (url, time.monotonic())
            try:
                _keys = {k.key_id: k.key for k in jwt.PyJWKSet.from_dict(fetch_keys(url)).keys}
                _read_at = time.monotonic()
            except (httpx.HTTPError, jwt.PyJWTError, ValueError) as exc:
                logger.error("sign-in keys could not be read: %s", type(exc).__name__)
                # One slow answer must not sign everyone out. Tried again in a minute.
                if time.monotonic() - _read_at >= KEEP_KEYS_S:
                    _keys = {}
        return _keys.get(key_id)


def user_of(token: str) -> str | None:
    """The id of the signed-in user, or None if the token is not a good one."""
    url = supabase_url()
    try:
        header = jwt.get_unverified_header(token)
        algorithm = header.get("alg")
        if algorithm == "HS256":  # projects that still sign with a shared secret
            key = get_secret("QE_SUPABASE_JWT_SECRET")
        elif algorithm in ("ES256", "RS256"):
            key = _public_key(url, header.get("kid"))
        else:
            key = None
        if key is None:
            return None
        claims = jwt.decode(
            token, key, algorithms=[algorithm], audience="authenticated",
            issuer=f"{url}/auth/v1", leeway=30, options={"require": ["exp", "sub", "aud", "iss"]})
    except (jwt.PyJWTError, ValueError, TypeError) as exc:
        logger.info("token refused: %s", type(exc).__name__)
        return None
    if claims.get("role") != "authenticated" or claims.get("is_anonymous"):
        return None
    return _uuid(str(claims["sub"]))


def identify(header: bytes, host: str | None, headers: dict[bytes, bytes]) -> Caller | str:
    """The caller, or why the request is refused."""
    scheme, _, token = header.partition(b" ")
    token = token.strip() if scheme.lower() == b"bearer" else b""
    key = admin_key()
    has_key = bool(key) and hmac.compare_digest(token, key.encode())
    if not supabase_url():
        if not from_this_computer(host, headers):
            return "sign-in is not set up, so this server accepts requests from its own computer only"
        if b"origin" in headers and not from_this_computers_page(headers[b"origin"]):
            return "a web page of another site may not use this server"
        return LOCAL if has_key or not key else "missing or wrong admin key"
    if has_key:
        owner = operator_id()
        return Caller(owner, True) if owner else "the admin key has no account: QE_OPERATOR_ID is empty"
    user = user_of(token.decode("latin-1")) if token else None
    return Caller(user, user == operator_id()) if user else "sign in, or send the admin key"


class AuthMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"] not in PUBLIC_PATHS:
            headers = dict(scope["headers"])
            client = scope.get("client")
            # A thread: reading Supabase's keys can wait for the network.
            caller = await asyncio.to_thread(
                identify, headers.get(b"authorization", b""), client[0] if client else None, headers)
            if isinstance(caller, str):
                response = JSONResponse(
                    {"detail": caller}, status_code=401, headers={"WWW-Authenticate": "Bearer"})
                return await response(scope, receive, send)
            scope.setdefault("state", {})["caller"] = caller
        await self.app(scope, receive, send)
