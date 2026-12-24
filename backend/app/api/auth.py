"""One admin key for the whole API (Q7).

Every path except /health needs `Authorization: Bearer <QE_ADMIN_KEY>`. With
no key configured, only loopback clients are served. The key is never logged.
A reverse proxy on the same machine makes every client look like loopback, so
set the key before putting one in front.
"""

import hmac
import logging

from starlette.responses import JSONResponse

from app.config import get_secret

logger = logging.getLogger(__name__)

PUBLIC_PATHS = ("/health",)


def admin_key() -> str | None:
    return get_secret("QE_ADMIN_KEY")


def is_loopback(host: str | None) -> bool:
    return host in ("127.0.0.1", "::1", "::ffff:127.0.0.1")


def warn_if_open() -> None:
    if not admin_key():
        logger.warning("QE_ADMIN_KEY is empty: only loopback clients are accepted")


def allowed(header: bytes, host: str | None) -> bool:
    key = admin_key()
    if not key:
        return is_loopback(host)
    scheme, _, token = header.partition(b" ")
    return scheme.lower() == b"bearer" and hmac.compare_digest(token.strip(), key.encode())


class AdminKeyMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"] not in PUBLIC_PATHS:
            header = dict(scope["headers"]).get(b"authorization", b"")
            client = scope.get("client")
            if not allowed(header, client[0] if client else None):
                response = JSONResponse(
                    {"detail": "missing or wrong admin key"}, status_code=401,
                    headers={"WWW-Authenticate": "Bearer"},
                )
                return await response(scope, receive, send)
        await self.app(scope, receive, send)
