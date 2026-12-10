"""Speculative web search for an Advanced turn: bounded, cached, allowlisted (ADV-013)."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from collections.abc import Iterable
from dataclasses import dataclass, replace
from urllib.parse import urlsplit

from app.domain.interfaces.cache_provider import ICacheProvider
from app.domain.interfaces.web_search import IWebSearch, WebSearchHit
from app.domain.services.guardrails.injection_guard import (
    ContentSource,
    GuardAction,
    InjectionGuard,
)

log = logging.getLogger(__name__)

DEGRADED_WEB_TIMEOUT = "web_timeout"
DEGRADED_WEB_ERROR = "web_error"
SNIPPET_MAX_CHARS = 500
# A provider ranks its own results; extra ones survive the allowlist filter.
OVERFETCH_FACTOR = 3
CACHE_KEY_PREFIX = "chisa:adv_web:"
KEY_DIGEST_CHARS = 32
CACHED_HIT_FIELDS = 3
_WHITESPACE = re.compile(r"\s+")

TIER_WEB_OFFICIAL = "web_official"
TIER_WEB_WIKI = "web_wiki"
TIER_COMMUNITY = "community"
# A page outside the tier policy, such as the Agentic loop's own search.
TIER_WEB_OTHER = "web"
# The model reads this tag, so it can tell players' speculation apart from canon in its own words.
COMMUNITY_TEXT_LABEL = "[community post: player speculation, not canon]"


@dataclass(frozen=True)
class CommunitySource:
    """A forum area named by host and path prefix, because a whole host is too broad."""

    host: str
    path: tuple[str, ...]


@dataclass(frozen=True)
class WebSettings:
    # Legacy allowlist (ADV_WEB_ALLOWED_DOMAINS): its hosts are wiki tier unless official.
    allowed_domains: tuple[str, ...]
    timeout_seconds: float = 2.5
    max_results: int = 3
    cache_ttl_seconds: int = 3_600
    # Theory questions read community posts and wiki pages together, so they keep more hits.
    theory_max_results: int = 5
    official_domains: tuple[str, ...] = ()
    wiki_domains: tuple[str, ...] = ()
    community_sources: tuple[CommunitySource, ...] = ()
    # A search the answer depends on runs beside retrieval, so it may wait longer for free.
    patient_timeout_seconds: float = 4.0


@dataclass(frozen=True)
class WebSource:
    title: str
    url: str
    tier: str = TIER_WEB_WIKI


@dataclass(frozen=True)
class WebFindings:
    """Fenced snippets for the Composer's untrusted block, and the links shown to the user."""

    texts: tuple[str, ...] = ()
    sources: tuple[WebSource, ...] = ()
    degraded: tuple[str, ...] = ()
    timed_out: bool = False


def parse_domains(raw: str) -> tuple[str, ...]:
    return tuple(part.strip().lower() for part in raw.split(",") if part.strip())


def parse_community_sources(raw: str) -> tuple[CommunitySource, ...]:
    """Entries look like `reddit.com/r/WutheringWaves`; one without a path is ignored."""
    sources = []
    for entry in raw.split(","):
        host, _, path = entry.strip().partition("/")
        segments = tuple(part.lower() for part in path.split("/") if part)
        if host and segments:
            sources.append(CommunitySource(host.lower(), segments))
    return tuple(sources)


def _host_of(url: str) -> str | None:
    try:
        return (urlsplit(url).hostname or "").lower() or None
    except ValueError:
        return None


def _host_matches(host: str, domain: str) -> bool:
    return host == domain or host.endswith(f".{domain}")


def _in_community(url: str, host: str, source: CommunitySource) -> bool:
    """Whole path segments only, so /r/WutheringWavesX is not /r/WutheringWaves."""
    if not _host_matches(host, source.host):
        return False
    segments = tuple(part.lower() for part in urlsplit(url).path.split("/") if part)
    return segments[: len(source.path)] == source.path


def tier_of_url(url: str, settings: WebSettings) -> str | None:
    """The trust tier of an allowed URL, or None when no tier admits it."""
    host = _host_of(url)
    if host is None:
        return None
    if any(_host_matches(host, domain) for domain in settings.official_domains):
        return TIER_WEB_OFFICIAL
    wiki = (*settings.wiki_domains, *settings.allowed_domains)
    if any(_host_matches(host, domain) for domain in wiki):
        return TIER_WEB_WIKI
    if any(_in_community(url, host, source) for source in settings.community_sources):
        return TIER_COMMUNITY
    return None


def search_domains(settings: WebSettings) -> tuple[str, ...]:
    """Every host a tier admits, so the provider only returns pages that can survive the filter."""
    hosts = (
        *settings.official_domains,
        *settings.wiki_domains,
        *settings.allowed_domains,
        *(source.host for source in settings.community_sources),
    )
    return tuple(dict.fromkeys(hosts))


def _cache_key(query: str, domains: tuple[str, ...]) -> str:
    normalized = _WHITESPACE.sub(" ", query.strip().lower())
    scoped = f"{normalized}|{','.join(sorted(domains))}"
    digest = hashlib.sha256(scoped.encode("utf-8")).hexdigest()[:KEY_DIGEST_CHARS]
    return CACHE_KEY_PREFIX + digest


def _text(hit: WebSearchHit, tier: str) -> str:
    label = f"{COMMUNITY_TEXT_LABEL} " if tier == TIER_COMMUNITY else ""
    return f"{label}{hit.title} ({hit.url}): {hit.snippet.strip()[:SNIPPET_MAX_CHARS]}"


class WebContext:
    """One entry point, so the corrective step can ask for the same bounded search later."""

    def __init__(
        self,
        search: IWebSearch,
        settings: WebSettings,
        *,
        cache: ICacheProvider | None = None,
        guard: InjectionGuard | None = None,
    ) -> None:
        self._search = search
        self._settings = settings
        self._cache = cache
        self._guard = guard or InjectionGuard()

    async def find(
        self, query: str, *, wide: bool = False, patient: bool = False
    ) -> WebFindings:
        """Never raises: a slow or failing search leaves the turn without web, with a reason."""
        if not query.strip():
            return WebFindings()
        limit = self._settings.theory_max_results if wide else self._settings.max_results
        scope = self._scope(wide)
        try:
            hits = await asyncio.wait_for(
                self._hits(query, limit, scope), self._timeout(patient)
            )
        except TimeoutError:
            return WebFindings(degraded=(DEGRADED_WEB_TIMEOUT,), timed_out=True)
        except Exception:  # noqa: BLE001 - a failing search must not fail the turn
            log.warning("web search failed", exc_info=True)
            return WebFindings(degraded=(DEGRADED_WEB_ERROR,))
        return self._findings(hits, limit, scope)

    def _timeout(self, patient: bool) -> float:
        base = self._settings.timeout_seconds
        return max(base, self._settings.patient_timeout_seconds) if patient else base

    def _scope(self, wide: bool) -> WebSettings:
        """Community posts are speculation, so only a theory search may read them (ADR-0009)."""
        return self._settings if wide else replace(self._settings, community_sources=())

    async def _hits(
        self, query: str, limit: int, scope: WebSettings
    ) -> tuple[WebSearchHit, ...]:
        domains = search_domains(scope)
        # The limit is in the key, or a narrow search would serve a wider one too few hits.
        key = _cache_key(f"{query}|{limit}", domains)
        cached = await self._cached(key)
        if cached is not None:
            return cached
        hits = await self._search.search(query, limit * OVERFETCH_FACTOR, domains)
        await self._remember(key, hits)
        return hits

    async def _cached(self, key: str) -> tuple[WebSearchHit, ...] | None:
        if self._cache is None:
            return None
        try:
            raw = await self._cache.get_json(key)
        except Exception:  # noqa: BLE001 - a cache miss is only slower
            log.warning("web cache read failed", exc_info=True)
            return None
        if not isinstance(raw, list):
            return None
        return tuple(WebSearchHit(*entry) for entry in raw if len(entry) == CACHED_HIT_FIELDS)

    async def _remember(self, key: str, hits: tuple[WebSearchHit, ...]) -> None:
        if self._cache is None or not hits:
            return
        try:
            payload = [[hit.url, hit.title, hit.snippet] for hit in hits]
            await self._cache.set_json(key, payload, ttl=self._settings.cache_ttl_seconds)
        except Exception:  # noqa: BLE001 - a lost cache write only costs a repeat search
            log.warning("web cache write failed", exc_info=True)

    def _findings(
        self, hits: Iterable[WebSearchHit], limit: int, scope: WebSettings
    ) -> WebFindings:
        usable = [
            (hit, tier)
            for hit in hits
            if hit.snippet.strip()
            and (tier := tier_of_url(hit.url, scope))
            and self._safe(hit)
        ][:limit]
        return WebFindings(
            texts=tuple(_text(hit, tier) for hit, tier in usable),
            sources=tuple(WebSource(hit.title, hit.url, tier) for hit, tier in usable),
        )

    def _safe(self, hit: WebSearchHit) -> bool:
        assessment = self._guard.assess(f"{hit.title}\n{hit.snippet}", ContentSource.WEB)
        return assessment.action is GuardAction.ALLOW
