"""Trusted client network address, shared by rate limiting and the human check."""

from __future__ import annotations

import ipaddress
from functools import lru_cache
from typing import Any

from app.config.settings import settings

IpNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network


@lru_cache(maxsize=8)
def _parse_cidrs(cidrs: str) -> tuple[IpNetwork, ...]:
    values = (value.strip() for value in cidrs.split(","))
    return tuple(ipaddress.ip_network(value, strict=False) for value in values if value)


def parse_trusted_proxy_networks() -> tuple[IpNetwork, ...]:
    # Cached per CIDR string, so a changed setting is picked up without re-parsing per request.
    return _parse_cidrs(settings.TRUSTED_PROXY_CIDRS)


def clear_trusted_proxy_cache() -> None:
    _parse_cidrs.cache_clear()


def trusted_client_ip(request: Any, networks: tuple[IpNetwork, ...] | None = None) -> str:
    """Peer address, or the first X-Forwarded-For hop only when the peer is a trusted proxy."""
    trusted = parse_trusted_proxy_networks() if networks is None else networks
    peer_ip = request.client.host if request.client else "unknown"
    try:
        peer_address = ipaddress.ip_address(peer_ip)
    except ValueError:
        return peer_ip
    if not any(peer_address in network for network in trusted):
        return peer_ip
    forwarded = request.headers.get("X-Forwarded-For", "")
    candidate = forwarded.split(",", maxsplit=1)[0].strip()
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return peer_ip
