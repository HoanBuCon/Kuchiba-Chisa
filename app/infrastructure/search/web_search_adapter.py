"""IWebSearch over a v1 search provider, keeping only URLs safe to cite (ADV-013, FR-RAG-010)."""

from __future__ import annotations

import ipaddress
from urllib.parse import urlsplit

from app.domain.interfaces.search_provider import ISearchProvider
from app.domain.interfaces.web_search import WebSearchHit
from app.infrastructure.logging.logger import get_logger
from app.shared.security.network_destinations import is_forbidden_ip

log = get_logger(__name__)

ALLOWED_SCHEMES = frozenset({"http", "https"})
LOCAL_HOST_SUFFIXES = (".localhost", ".local", ".internal")


def is_citable_url(url: str) -> bool:
    """Same destination rules as the v1 page fetcher, without resolving DNS: nothing is fetched."""
    try:
        parts = urlsplit(url)
        host = parts.hostname
    except ValueError:
        return False
    if parts.scheme not in ALLOWED_SCHEMES or not host:
        return False
    if parts.username is not None or parts.password is not None:
        return False
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return host != "localhost" and not host.endswith(LOCAL_HOST_SUFFIXES)
    return not is_forbidden_ip(host)


class ProviderWebSearch:
    def __init__(self, provider: ISearchProvider) -> None:
        self._provider = provider

    async def search(
        self, query: str, limit: int, domains: tuple[str, ...] = ()
    ) -> tuple[WebSearchHit, ...]:
        result = await self._provider.search(query, domains)
        if result is None:
            return ()
        # Unpaired lists cannot be matched, and a wrong URL would mis-attribute a snippet.
        if len(result.snippets) != len(result.urls):
            log.warning("web search provider returned unpaired snippets and urls")
            return ()
        hits = (
            WebSearchHit(url, urlsplit(url).hostname or url, snippet)
            for snippet, url in zip(result.snippets, result.urls, strict=True)
            if is_citable_url(url)
        )
        return tuple(hits)[:limit]
