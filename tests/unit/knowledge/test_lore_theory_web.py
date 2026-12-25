"""ADV-003, ADV-013: theory rule, provider-side domain scope and its cache key."""

from __future__ import annotations

import asyncio
from typing import Any, cast

import httpx
import pytest

from app.config.settings import Settings
from app.domain.interfaces.web_search import WebSearchHit
from app.domain.services.knowledge.lane_router import Lane
from app.domain.services.knowledge.understanding import (
    QuestionType,
    Understanding,
    asks_for_theory,
    with_theory_rule,
)
from app.domain.services.knowledge.web_context import (
    CommunitySource,
    WebContext,
    WebSettings,
    parse_community_sources,
    search_domains,
    tier_of_url,
)
from app.infrastructure.knowledge.llm_question_understander import PLAN_PROMPT
from app.infrastructure.search import providers
from app.infrastructure.search.providers import (
    DDGScraperSearchProvider,
    SerperSearchProvider,
    TavilySearchProvider,
    with_site_clause,
)
from app.infrastructure.search.web_search_adapter import ProviderWebSearch

REDDIT = CommunitySource("reddit.com", ("r", "wutheringwaves"))
SETTINGS = WebSettings(
    (),
    wiki_domains=("wutheringwaves.fandom.com",),
    official_domains=("wutheringwaves.kurogames.com",),
    community_sources=(REDDIT,),
)


@pytest.mark.parametrize(
    "message",
    [
        "Có giả thuyết nào về Rover không?",
        "Lore ẩn của Tacet Field là gì?",
        "Cộng đồng nghĩ gì về Threnodian?",
        "Ai giải mã được dòng chữ này?",
        "Any theory about the Lament?",
    ],
)
def test_obvious_theory_wording_is_recognised(message: str) -> None:
    assert asks_for_theory(message, has_entity=True)


@pytest.mark.parametrize("message", ["Chisa sinh ra ở đâu?", "Vũ khí của Jiyan là gì?"])
def test_plain_questions_are_not_theory(message: str) -> None:
    assert not asks_for_theory(message)


@pytest.mark.parametrize(
    ("guess", "expected"),
    [
        (QuestionType.LORE_CANON, QuestionType.LORE_THEORY),
        (None, QuestionType.LORE_THEORY),
        (QuestionType.PERSONAL, QuestionType.PERSONAL),
        (QuestionType.META_CURRENT, QuestionType.META_CURRENT),
    ],
)
def test_the_rule_only_reclassifies_canon_or_unknown(guess, expected) -> None:
    understood = Understanding(Lane.ADVANCED, "q", question_type=guess)

    assert with_theory_rule(understood, "giả thuyết về Rover").question_type is expected


def test_the_understander_prompt_names_the_theory_type() -> None:
    assert QuestionType.LORE_THEORY.value in PLAN_PROMPT


def test_search_domains_cover_every_tier_once() -> None:
    assert search_domains(SETTINGS) == (
        "wutheringwaves.kurogames.com",
        "wutheringwaves.fandom.com",
        "reddit.com",
    )


def test_community_defaults_admit_reddit_and_vs_battles() -> None:
    sources = parse_community_sources(Settings.model_fields["ADV_WEB_COMMUNITY_SOURCES"].default)
    web = WebSettings((), community_sources=sources)

    assert tier_of_url("https://www.reddit.com/r/WutheringWaves/comments/x", web) == "community"
    assert tier_of_url("https://reddit.com/r/other/comments/x", web) is None
    vs = "https://vsbattles.com/threads/wuthering-waves-discussion-thread.168352/page-2"
    assert tier_of_url(vs, web) == "community"


def test_theory_gets_five_results_and_others_three() -> None:
    fields = Settings.model_fields
    assert fields["ADV_WEB_THEORY_MAX_RESULTS"].default == 5
    assert fields["ADV_WEB_MAX_RESULTS"].default == 3


class Recorder:
    def __init__(self) -> None:
        self.calls: list[tuple[str, int, tuple[str, ...]]] = []

    async def search(self, query: str, limit: int, domains: tuple[str, ...] = ()):
        self.calls.append((query, limit, domains))
        return (WebSearchHit("https://reddit.com/r/WutheringWaves/c/1", "Post", "A theory."),)


class MemoryCache:
    def __init__(self) -> None:
        self.store: dict[str, Any] = {}

    async def get_json(self, key):
        return self.store.get(key)

    async def set_json(self, key, value, ttl=None):
        self.store[key] = value


async def test_a_theory_search_reaches_every_tier() -> None:
    search = Recorder()

    found = await WebContext(cast(Any, search), SETTINGS).find("q", wide=True)

    assert search.calls == [("q", 15, search_domains(SETTINGS))]
    assert [source.tier for source in found.sources] == ["community"]


async def test_other_searches_never_read_community_posts() -> None:
    search = Recorder()

    found = await WebContext(cast(Any, search), SETTINGS).find("q")

    assert search.calls == [("q", 9, ("wutheringwaves.kurogames.com", "wutheringwaves.fandom.com"))]
    assert found.sources == ()


async def test_the_cache_key_includes_the_limit() -> None:
    cache = MemoryCache()
    context = WebContext(cast(Any, Recorder()), SETTINGS, cache=cast(Any, cache))

    await context.find("q", wide=True)
    await context.find("q")

    assert len(cache.store) == 2


async def test_wide_search_keeps_the_theory_limit() -> None:
    search = Recorder()

    await WebContext(cast(Any, search), SETTINGS).find("q", wide=True)

    assert search.calls[0][1] == 15


async def test_the_cache_key_includes_the_domain_set() -> None:
    cache = MemoryCache()
    other = WebSettings((), community_sources=(REDDIT,))
    await WebContext(cast(Any, Recorder()), SETTINGS, cache=cast(Any, cache)).find("q")
    await WebContext(cast(Any, Recorder()), other, cache=cast(Any, cache)).find("q")

    assert len(cache.store) == 2


def test_site_clause_is_empty_without_domains() -> None:
    assert with_site_clause("q", ()) == "q"
    assert with_site_clause("q", ("a.com", "b.org")) == "q (site:a.com OR site:b.org)"


class FakeResponse:
    status_code = 200
    text = ""

    def json(self):
        return {"results": [{"content": "c", "url": "https://a.com/x"}], "organic": []}


class FakeHttp:
    def __init__(self) -> None:
        self.json: dict[str, Any] = {}
        self.content = b""

    async def post(self, url, **kwargs):
        self.json = kwargs.get("json") or {}
        self.content = kwargs.get("content") or b""
        return FakeResponse()


@pytest.fixture
def paid_search(monkeypatch):
    monkeypatch.setattr(providers.settings, "ENABLE_PAID_SEARCH", True)
    monkeypatch.setattr(providers.settings, "TAVILY_API_KEY", "test-key")
    monkeypatch.setattr(providers.settings, "SERPER_API_KEY", "test-key")


async def test_tavily_passes_include_domains(paid_search) -> None:
    http = FakeHttp()

    await TavilySearchProvider(cast(Any, http)).search("q", ("reddit.com",))

    assert http.json["include_domains"] == ["reddit.com"]


async def test_tavily_omits_include_domains_when_unscoped(paid_search) -> None:
    http = FakeHttp()

    await TavilySearchProvider(cast(Any, http)).search("q")

    assert "include_domains" not in http.json


async def test_serper_appends_a_site_clause(paid_search) -> None:
    http = FakeHttp()

    await SerperSearchProvider(cast(Any, http)).search("q", ("a.com", "b.org"))

    assert http.json["q"] == "q (site:a.com OR site:b.org)"


async def test_ddg_appends_a_site_clause() -> None:
    http = FakeHttp()

    await DDGScraperSearchProvider(cast(Any, http)).search("q", ("a.com",))

    assert b"site%3Aa.com" in http.content


class SlowPhasesHttp:
    """Each phase fits its own timeout, yet connect plus read together overrun the total."""

    def __init__(self, phase_seconds: float, phases: int = 2) -> None:
        self.phase_seconds = phase_seconds
        self.phases = phases
        self.timeout_arg: float | None = None

    async def post(self, url, **kwargs):
        self.timeout_arg = kwargs["timeout"]
        for _ in range(self.phases):
            await asyncio.sleep(self.phase_seconds)
        return FakeResponse()


class RecordingTelemetry:
    def __init__(self) -> None:
        self.outcomes: list[str | None] = []

    def count(self, signal, dimensions, amount=1) -> None:
        self.outcomes.append(dimensions.outcome)

    def observe(self, signal, value_seconds, dimensions) -> None:
        pass


async def test_tavily_total_deadline_covers_all_phases(paid_search, monkeypatch) -> None:
    monkeypatch.setattr(providers.settings, "TAVILY_TIMEOUT_SECONDS", 0.1)
    http = SlowPhasesHttp(phase_seconds=0.07)

    with pytest.raises(TimeoutError):
        await TavilySearchProvider(cast(Any, http)).search("q")

    assert http.timeout_arg == 0.1


async def test_tavily_httpx_phase_timeout_becomes_timeout_error(paid_search) -> None:
    class PhaseTimeoutHttp:
        async def post(self, url, **kwargs):
            raise httpx.ConnectTimeout("slow connect")

    with pytest.raises(TimeoutError):
        await TavilySearchProvider(cast(Any, PhaseTimeoutHttp())).search("q")


async def test_serper_total_deadline_covers_all_phases(paid_search, monkeypatch) -> None:
    monkeypatch.setattr(providers, "SERPER_TIMEOUT_SECONDS", 0.1)

    with pytest.raises(TimeoutError):
        await SerperSearchProvider(cast(Any, SlowPhasesHttp(0.07))).search("q")


async def test_tavily_within_deadline_still_returns_results(paid_search) -> None:
    result = await TavilySearchProvider(cast(Any, SlowPhasesHttp(0.0))).search("q")

    assert result is not None and result.snippets == ["c"]


async def test_provider_timeout_is_counted_as_timeout_outcome(paid_search, monkeypatch) -> None:
    monkeypatch.setattr(providers.settings, "TAVILY_TIMEOUT_SECONDS", 0.1)
    telemetry = RecordingTelemetry()
    provider = TavilySearchProvider(cast(Any, SlowPhasesHttp(0.07)))
    context = WebContext(
        ProviderWebSearch(provider), SETTINGS, telemetry=cast(Any, telemetry)
    )

    findings = await context.find("q")

    assert findings.timed_out
    assert telemetry.outcomes[-1] == "timeout"
