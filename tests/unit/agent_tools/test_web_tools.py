"""`web_search`: lore allowed, bounds, untrusted marking, URL policy (ADV-013, STD-AI-009)."""

import pytest

from app.application import dependencies
from app.domain.interfaces.search_provider import SearchResult
from app.domain.interfaces.web_search import WebSearchHit
from app.domain.services.agent_tools.ledger import EvidenceLedger
from app.domain.services.agent_tools.registry import ToolErrorKind, ToolRegistry
from app.domain.services.agent_tools.tool_context import TurnScope, bind_turn_scope
from app.domain.services.agent_tools.web_tools import (
    BOUNDARY_CLOSE,
    SNIPPET_MAX_CHARS,
    WEB_RESULT_LIMIT,
    web_search_tool,
)
from app.infrastructure.search.web_search_adapter import ProviderWebSearch, is_citable_url


class FakeSearch:
    def __init__(self, hits: tuple[WebSearchHit, ...]) -> None:
        self.hits = hits
        self.calls: list[tuple[str, int]] = []

    async def search(
        self, query: str, limit: int, domains: tuple[str, ...] = ()
    ) -> tuple[WebSearchHit, ...]:
        self.calls.append((query, limit))
        return self.hits


class FakeProvider:
    name = "fake"

    def __init__(self, result: SearchResult | None) -> None:
        self.result = result
        self.domains: tuple[str, ...] = ()

    async def search(self, query: str, domains: tuple[str, ...] = ()) -> SearchResult | None:
        self.domains = domains
        return self.result


def _hit(n: int = 1, snippet: str = "patch notes") -> WebSearchHit:
    return WebSearchHit(f"https://example.com/{n}", f"Title {n}", snippet)


async def _run(search: FakeSearch, scope: TurnScope | None = None):
    registry = ToolRegistry((web_search_tool(search),))
    ledger = EvidenceLedger()
    if scope is None:
        return await registry.execute("web_search", {"query": "patch"}, step=1, ledger=ledger)
    with bind_turn_scope(scope):
        return await registry.execute("web_search", {"query": "patch"}, step=1, ledger=ledger)


async def test_web_results_are_marked_web_untrusted_and_carry_the_url() -> None:
    result = await _run(FakeSearch((_hit(),)), TurnScope("u", False))

    (entry,) = result.entries
    evidence = entry.evidence
    assert evidence.kind == "web"
    assert evidence.provenance.source_type == "web"
    assert evidence.provenance.source_id == "https://example.com/1"
    assert evidence.provenance.source_title == "Title 1"
    assert evidence.text.startswith("[UNTRUSTED WEB CONTENT from https://example.com/1")
    assert evidence.text.endswith(BOUNDARY_CLOSE)
    assert entry.tool == "web_search"


async def test_a_lore_turn_may_search_too() -> None:
    search = FakeSearch((_hit(),))

    result = await _run(search, TurnScope("u", False))

    assert result.error is None
    assert len(search.calls) == 1


async def test_the_adapter_forwards_the_domain_restriction() -> None:
    provider = FakeProvider(None)

    await ProviderWebSearch(provider).search("q", 4, ("reddit.com",))

    assert provider.domains == ("reddit.com",)


async def test_any_turn_and_a_scopeless_call_may_search() -> None:
    assert (await _run(FakeSearch((_hit(),)))).error is None
    assert (await _run(FakeSearch((_hit(),)), TurnScope("u", True))).error is None


async def test_results_and_snippets_are_bounded() -> None:
    hits = tuple(_hit(n, "Z" * (SNIPPET_MAX_CHARS * 3)) for n in range(WEB_RESULT_LIMIT + 3))
    search = FakeSearch(hits)
    result = await _run(search)

    assert search.calls == [("patch", WEB_RESULT_LIMIT)]
    assert len(result.entries) == WEB_RESULT_LIMIT
    for entry in result.entries:
        assert entry.evidence.text.count("Z") == SNIPPET_MAX_CHARS


async def test_empty_snippets_are_dropped() -> None:
    result = await _run(FakeSearch((_hit(1, "   "), _hit(2))))

    assert [entry.evidence.provenance.source_id for entry in result.entries] == [
        "https://example.com/2"
    ]


async def test_the_query_length_is_validated() -> None:
    registry = ToolRegistry((web_search_tool(FakeSearch(())),))
    result = await registry.execute(
        "web_search", {"query": "q" * 1000}, step=1, ledger=EvidenceLedger()
    )

    assert result.error is not None
    assert result.error.kind is ToolErrorKind.INVALID_ARGUMENTS


@pytest.mark.parametrize("url", ["https://example.com/a", "http://8.8.8.8/x"])
def test_public_urls_are_citable(url: str) -> None:
    assert is_citable_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "ftp://example.com/x",
        "http://127.0.0.1/admin",
        "http://169.254.169.254/latest/meta-data",
        "http://10.0.0.5/",
        "http://[::1]/",
        "http://localhost/",
        "http://printer.local/",
        "https://user:pass@example.com/",
        "not a url",
    ],
)
def test_unsafe_urls_are_not_citable(url: str) -> None:
    assert not is_citable_url(url)


async def test_the_adapter_drops_unsafe_urls_and_unpaired_results() -> None:
    result = SearchResult(
        snippets=["a", "b", "c"],
        urls=["https://example.com/a", "http://127.0.0.1/x", "https://example.org/c"],
        provider="fake",
    )
    hits = await ProviderWebSearch(FakeProvider(result)).search("q", 4)
    assert [hit.url for hit in hits] == ["https://example.com/a", "https://example.org/c"]
    assert hits[0].title == "example.com"

    unpaired = SearchResult(snippets=["a", "b"], urls=["https://example.com/a"], provider="fake")
    assert await ProviderWebSearch(FakeProvider(unpaired)).search("q", 4) == ()
    assert await ProviderWebSearch(FakeProvider(None)).search("q", 4) == ()


@pytest.mark.parametrize(
    ("enabled", "key", "registered"),
    [(True, "k", True), (False, "k", False), (True, None, False), (False, None, False)],
)
def test_registration_needs_the_paid_search_flag_and_a_key(
    monkeypatch, enabled: bool, key: str | None, registered: bool
) -> None:
    monkeypatch.setattr(dependencies.settings, "ENABLE_PAID_SEARCH", enabled)
    monkeypatch.setattr(dependencies.settings, "TAVILY_API_KEY", key)
    registry = ToolRegistry()

    dependencies._register_web_search(registry)

    assert [spec.name for spec in registry.specs()] == (["web_search"] if registered else [])
