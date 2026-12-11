import asyncio
import re
import urllib.parse
from typing import Any

import httpx

from app.config.settings import settings
from app.domain.interfaces.search_provider import ISearchProvider, SearchResult
from app.infrastructure.logging.logger import get_logger

log = get_logger(__name__)

COMMON_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7",
}

# The widest caller limit (theory questions); each caller trims to its own.
TAVILY_MAX_RESULTS = 5
SERPER_TIMEOUT_SECONDS = 3.5


def with_site_clause(query: str, domains: tuple[str, ...]) -> str:
    """Engines without a domain filter take it as `(site:a OR site:b)` inside the query."""
    if not domains:
        return query
    return f"{query} ({' OR '.join(f'site:{domain}' for domain in domains)})"


async def post_within_deadline(
    client: httpx.AsyncClient, url: str, deadline_seconds: float, **kwargs: Any
) -> httpx.Response:
    """httpx times each phase on its own, so the whole call needs its own total deadline."""
    try:
        async with asyncio.timeout(deadline_seconds):
            return await client.post(url, timeout=deadline_seconds, **kwargs)
    except httpx.TimeoutException as ex:
        raise TimeoutError(f"search request exceeded {deadline_seconds}s") from ex


class TavilySearchProvider(ISearchProvider):
    def __init__(self, http_client: httpx.AsyncClient):
        self._http_client = http_client

    @property
    def name(self) -> str:
        return "tavily"

    async def search(self, query: str, domains: tuple[str, ...] = ()) -> SearchResult | None:
        if not (settings.ENABLE_PAID_SEARCH and settings.TAVILY_API_KEY):
            return None

        body: dict[str, Any] = {
            "api_key": settings.TAVILY_API_KEY,
            "query": query,
            "max_results": TAVILY_MAX_RESULTS,
        }
        if domains:
            body["include_domains"] = list(domains)
        try:
            log.info("Trying Tavily Search API...")
            res = await post_within_deadline(
                self._http_client,
                "https://api.tavily.com/search",
                settings.TAVILY_TIMEOUT_SECONDS,
                json=body,
                headers=COMMON_HEADERS,
            )
            if res.status_code == 200:
                data = res.json()
                results = data.get("results", [])
                snippets = [r.get("content", "") for r in results if r.get("content")]
                urls = [r.get("url", "") for r in results if r.get("url")]
                if snippets:
                    log.info("Tavily Search API succeeded")
                    return SearchResult(snippets=snippets, urls=urls, provider=self.name)
        except TimeoutError:
            log.warning("Tavily Search timed out")
            raise
        except Exception as ex:
            log.warning("Tavily Search failed", error_type=type(ex).__name__)
        return None

class SerperSearchProvider(ISearchProvider):
    def __init__(self, http_client: httpx.AsyncClient):
        self._http_client = http_client

    @property
    def name(self) -> str:
        return "serper"

    async def search(self, query: str, domains: tuple[str, ...] = ()) -> SearchResult | None:
        if not (settings.ENABLE_PAID_SEARCH and settings.SERPER_API_KEY):
            return None
            
        try:
            log.info("Trying Serper Search API...")
            headers = {**COMMON_HEADERS, "X-API-KEY": settings.SERPER_API_KEY, "Content-Type": "application/json"}
            res = await post_within_deadline(
                self._http_client,
                "https://google.serper.dev/search",
                SERPER_TIMEOUT_SECONDS,
                headers=headers,
                json={"q": with_site_clause(query, domains), "num": 4},
            )
            if res.status_code == 200:
                data = res.json()
                results = data.get("organic", [])
                snippets = [r.get("snippet", "") for r in results if r.get("snippet")]
                urls = [r.get("link", "") for r in results if r.get("link")]
                if snippets:
                    log.info("Serper Search API succeeded")
                    return SearchResult(snippets=snippets, urls=urls, provider=self.name)
        except TimeoutError:
            log.warning("Serper Search timed out")
            raise
        except Exception as ex:
            log.warning("Serper Search failed", error_type=type(ex).__name__)
        return None

class DDGScraperSearchProvider(ISearchProvider):
    def __init__(self, http_client: httpx.AsyncClient):
        self._http_client = http_client

    @property
    def name(self) -> str:
        return "html_scraper"

    def _parse_snippets(self, html: str) -> list[str]:
        patterns = [
            r'<a class="result__snippet"[^>]*>(.*?)</a>',
            r'<div class="result__snippet"[^>]*>(.*?)</div>',
            r'class="result__body"[^>]*>(.*?)</div>',
            r'class=[\'"]result-snippet[\'"][^>]*>(.*?)</td>',
        ]
        import html as html_lib
        snippets = []
        for pattern in patterns:
            raw = re.findall(pattern, html, re.DOTALL)
            if raw:
                for s in raw:
                    c = re.sub(r'<[^>]+>', '', s)
                    c = html_lib.unescape(c)
                    c = re.sub(r'\s+', ' ', c).strip()
                    if c and len(c) >= 25 and c not in snippets:
                        snippets.append(c)
        return snippets

    def _extract_urls(self, html: str) -> list[str]:
        urls = []
        matches = re.findall(r'href="([^"]*uddg=[^"]*)"', html)
        for m in matches:
            try:
                parsed = urllib.parse.urlparse(m)
                query_params = urllib.parse.parse_qs(parsed.query)
                if 'uddg' in query_params:
                    u = query_params['uddg'][0]
                    if u not in urls and u.startswith("http"):
                        urls.append(u)
            except Exception:
                pass
        if not urls:
            matches = re.findall(r'href="(https?://[^"]+)"', html)
            for m in matches:
                if "duckduckgo.com" not in m and m not in urls:
                    urls.append(m)
        return urls

    async def search(self, query: str, domains: tuple[str, ...] = ()) -> SearchResult | None:
        query = with_site_clause(query, domains)
        sanitized_query = re.sub(r'[\(\)\[\]\{\}\"\']', ' ', query)
        sanitized_query = re.sub(r'\s+', ' ', sanitized_query).strip()

        queries_to_try = [query]
        if sanitized_query and sanitized_query != query:
            queries_to_try.append(sanitized_query)

        endpoints = [
            "https://html.duckduckgo.com/html/",
            "https://lite.duckduckgo.com/lite/",
        ]

        post_headers = {
            **COMMON_HEADERS,
            "Content-Type": "application/x-www-form-urlencoded; charset=utf-8",
        }

        for q in queries_to_try:
            body_bytes = urllib.parse.urlencode({"q": q}, encoding="utf-8").encode("utf-8")
            for ep in endpoints:
                try:
                    log.info(
                        "Running resilient DDG POST search...", endpoint=ep, query_chars=len(q)
                    )
                    response = await self._http_client.post(
                        ep,
                        content=body_bytes,
                        timeout=5.0,
                        headers=post_headers
                    )
                    if 200 <= response.status_code < 300:
                        snippets = self._parse_snippets(response.text)
                        urls = self._extract_urls(response.text)
                        if snippets:
                            log.info("DDG search succeeded ✓", endpoint=ep, count=len(snippets))
                            return SearchResult(snippets=snippets, urls=urls, provider=self.name)
                except Exception as ex:
                    log.warning(
                        "DDG search attempt failed",
                        endpoint=ep,
                        error_type=type(ex).__name__,
                    )

        return None
