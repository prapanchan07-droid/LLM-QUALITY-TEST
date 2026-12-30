"""Only public addresses, for the apps of users who are not the operator (T36).

Such a user chooses the address, and the platform sends to it from the server.
Without a check that could reach the server itself, its network or the cloud's
own services, and the connection test would show the answer. So the address must
be https, every address that the name has must be public, and the connection
goes to the address that was checked: a name that changes its answer between
the check and the connection (DNS rebinding) reaches nothing else.
"""

import asyncio
import ipaddress
import socket
from urllib.parse import urlsplit

import httpx

# Public by their number, but not places to send to. 168.63.129.16 is Azure's own,
# fec0::/10 the old way to number a private network, 3fff::/20 for documentation.
ALSO_BLOCKED = tuple(map(ipaddress.ip_network, (
    "192.0.0.0/24", "192.88.99.0/24", "168.63.129.16/32", "2001::/32", "2002::/16",
    "fec0::/10", "3fff::/20")))
REFUSED = "the address must be https and lead to a public server"


class NotPublic(ValueError):
    pass


def is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%")[0])
    ip = getattr(ip, "ipv4_mapped", None) or ip
    return (ip.is_global and not ip.is_multicast and not ip.is_reserved
            and not any(ip in network for network in ALSO_BLOCKED))


def _chosen(found: list) -> str:
    """One checked address. All of them must be public: we cannot tell which would be used."""
    addresses = [info[4][0] for info in found]
    if not addresses or not all(map(is_public, addresses)):
        raise NotPublic(REFUSED)
    return next((a for a in addresses if ":" not in a), addresses[0])  # IPv4 if there is one


def check_public_url(url: str) -> None:
    """Raises NotPublic. For what is saved; every request is checked again."""
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        raise NotPublic(REFUSED)
    try:
        _chosen(socket.getaddrinfo(parts.hostname, parts.port or 443, type=socket.SOCK_STREAM))
    except (OSError, UnicodeError):  # no such name
        raise NotPublic(REFUSED) from None


class PublicOnly(httpx.AsyncBaseTransport):
    """Sends a request only to a public https address."""

    def __init__(self, inner: httpx.AsyncBaseTransport | None = None):
        # trust_env off: a proxy from the environment would resolve the name itself.
        self._inner = inner or httpx.AsyncHTTPTransport(trust_env=False)

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.scheme != "https":
            raise NotPublic(REFUSED)
        name = request.url.raw_host.decode("ascii")
        try:
            found = await asyncio.get_running_loop().getaddrinfo(
                name, request.url.port or 443, type=socket.SOCK_STREAM)
        except (OSError, UnicodeError) as exc:
            raise httpx.ConnectError("no such server name", request=request) from exc
        # The Host header was set from the name and stays. TLS checks the name too.
        return await self._inner.handle_async_request(httpx.Request(
            request.method, request.url.copy_with(host=_chosen(found)), headers=request.headers,
            stream=request.stream, extensions={**request.extensions, "sni_hostname": name}))

    async def aclose(self) -> None:
        await self._inner.aclose()
