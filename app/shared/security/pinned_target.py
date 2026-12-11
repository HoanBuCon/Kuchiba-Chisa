"""One DNS-pinning step shared by every outbound fetcher of untrusted URLs.

Validating a hostname and then letting the HTTP client resolve it again lets a DNS
answer change in between (rebinding). Callers connect to the validated address
returned here and keep the original hostname only for the Host header and TLS SNI.
"""

from __future__ import annotations

import ipaddress
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit

from app.shared.security.network_destinations import NetworkDestinationError, is_forbidden_ip

_ALLOWED_SCHEMES = {"http": 80, "https": 443}

Resolver = Callable[[str, int], Awaitable[tuple[str, ...]]]


class UnsafeDestinationError(ValueError):
    """The requested URL or one of its redirect hops is not a public destination."""


@dataclass(frozen=True, slots=True)
class PinnedTarget:
    request_url: str
    host_header: str
    sni_hostname: str | None


def _format_ip_for_url(address: str) -> str:
    parsed = ipaddress.ip_address(address)
    return f"[{parsed.compressed}]" if parsed.version == 6 else parsed.compressed


async def resolve_pinned_target(url: str, resolver: Resolver) -> PinnedTarget:
    """Validate one hop and return a request target pinned to a public IP."""
    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    if scheme not in _ALLOWED_SCHEMES:
        raise UnsafeDestinationError("unsupported URL scheme")
    if parts.username or parts.password:
        raise UnsafeDestinationError("credentials in URL are not allowed")
    hostname = parts.hostname
    if not hostname:
        raise UnsafeDestinationError("URL has no host")
    try:
        port = parts.port or _ALLOWED_SCHEMES[scheme]
    except ValueError as error:
        raise UnsafeDestinationError("invalid URL port") from error

    try:
        literal = ipaddress.ip_address(hostname)
    except ValueError:
        literal = None

    if literal is not None:
        if is_forbidden_ip(literal.compressed):
            raise UnsafeDestinationError("destination is not public")
        address = literal.compressed
        sni_hostname = None
    else:
        try:
            addresses = await resolver(hostname, port)
        except NetworkDestinationError as error:
            raise UnsafeDestinationError("destination is not public") from error
        address = addresses[0]
        sni_hostname = hostname

    default_port = _ALLOWED_SCHEMES[scheme]
    netloc = _format_ip_for_url(address)
    if port != default_port:
        netloc = f"{netloc}:{port}"
    host_header = hostname if port == default_port else f"{hostname}:{port}"
    request_url = urlunsplit((scheme, netloc, parts.path or "/", parts.query, ""))
    return PinnedTarget(
        request_url=request_url,
        host_header=host_header,
        sni_hostname=sni_hostname if scheme == "https" else None,
    )


