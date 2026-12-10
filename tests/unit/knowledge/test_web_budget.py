"""ADV-013: paid web searches are budgeted, cached by normalized key, measured and reported."""

from __future__ import annotations

from typing import Any, cast

import pytest
from pydantic import ValidationError

from app.config.settings import Settings, settings
from app.domain.interfaces.observability import (
    CounterSignal,
    HistogramSignal,
    NoopOperationalTelemetry,
    TelemetryDimensions,
)
from app.domain.interfaces.web_budget import WebBudgetVerdict
from app.domain.services.knowledge.understanding import QuestionType, WebNeed
from app.domain.services.knowledge.web_context import (
    DEGRADED_WEB_BUDGET,
    DEGRADED_WEB_TIMEOUT,
    WebContext,
    WebReason,
    WebSettings,
    _cache_key,
)
from app.infrastructure.search.web_budget import RedisWebBudget, WebBudgetLimits
from tests.unit.knowledge.test_advanced_web import (
    ALLOWED,
    Cache,
    Search,
    Understander,
    _hit,
    _run,
    _service,
)

NOW = 1_800_000_000.0


class QuotaStore:
    """The all-or-nothing counter script, in memory."""

    def __init__(self, fail: bool = False) -> None:
        self.counts: dict[str, int] = {}
        self.fail = fail

    async def consume_daily_quota(self, keys: list[str], limits: list[int], ttl: int) -> int:
        if self.fail:
            raise ConnectionError("redis down")
        for index, (key, limit) in enumerate(zip(keys, limits, strict=True), start=1):
            if self.counts.get(key, 0) >= limit:
                return index
        for key in keys:
            self.counts[key] = self.counts.get(key, 0) + 1
        return 0


def _budget(
    store: QuotaStore, *, subject: int = 2, guild: int = 3, per_minute: int = 10, now: float = NOW
) -> RedisWebBudget:
    return RedisWebBudget(
        store, WebBudgetLimits(3_600, subject, guild, per_minute), clock=lambda: now
    )


class Recorder(NoopOperationalTelemetry):
    def __init__(self) -> None:
        self.counts: list[tuple[CounterSignal, TelemetryDimensions]] = []
        self.timings: list[tuple[HistogramSignal, TelemetryDimensions]] = []

    def count(self, signal, dimensions, amount=1) -> None:  # type: ignore[no-untyped-def]
        self.counts.append((signal, dimensions))

    def observe(self, signal, value_seconds, dimensions) -> None:  # type: ignore[no-untyped-def]
        self.timings.append((signal, dimensions))

    def outcomes(self, signal: CounterSignal) -> list[str | None]:
        return [dims.outcome for sig, dims in self.counts if sig is signal]


class TtlCache(Cache):
    def __init__(self) -> None:
        super().__init__()
        self.ttls: list[int | None] = []

    async def set_json(self, key, value, ttl=None):  # type: ignore[no-untyped-def]
        self.ttls.append(ttl)
        await super().set_json(key, value, ttl)


def _web(search, *, budget=None, cache=None, telemetry=None, **settings_kw) -> WebContext:  # type: ignore[no-untyped-def]
    web_settings = WebSettings(ALLOWED, **settings_kw)
    return WebContext(
        cast(Any, search), web_settings, cache=cast(Any, cache), budget=budget, telemetry=telemetry
    )


async def test_the_subject_budget_denies_once_spent() -> None:
    budget = _budget(QuotaStore(), subject=2)

    verdicts = [await budget.reserve("user-1", None) for _ in range(3)]

    assert verdicts == [WebBudgetVerdict.ALLOWED] * 2 + [WebBudgetVerdict.SUBJECT]
    assert await budget.reserve("user-2", None) is WebBudgetVerdict.ALLOWED


async def test_the_guild_budget_is_shared_by_its_members() -> None:
    budget = _budget(QuotaStore(), subject=10, guild=2)

    verdicts = [await budget.reserve(f"user-{n}", "guild-9") for n in range(3)]

    assert verdicts == [WebBudgetVerdict.ALLOWED] * 2 + [WebBudgetVerdict.GUILD]


async def test_the_global_per_minute_cap_resets_next_minute() -> None:
    store = QuotaStore()

    spent = [await _budget(store, per_minute=2).reserve(f"u{n}", None) for n in range(3)]
    later = await _budget(store, per_minute=2, now=NOW + 60).reserve("u9", None)

    assert spent[-1] is WebBudgetVerdict.GLOBAL
    assert later is WebBudgetVerdict.ALLOWED


async def test_a_denied_search_spends_none_of_the_counters() -> None:
    store = QuotaStore()
    budget = _budget(store, subject=1, per_minute=5)
    await budget.reserve("user-1", None)
    before = dict(store.counts)

    assert await budget.reserve("user-1", None) is WebBudgetVerdict.SUBJECT
    assert store.counts == before


async def test_an_unreadable_counter_store_refuses_the_search() -> None:
    budget = _budget(QuotaStore(fail=True))

    assert await budget.reserve("user-1", "guild-1") is WebBudgetVerdict.UNAVAILABLE


async def test_counter_keys_hold_no_raw_identity() -> None:
    store = QuotaStore()

    await _budget(store).reserve("discord:12345", "guild-777")

    assert store.counts
    assert not any("12345" in key or "777" in key for key in store.counts)


async def test_an_over_budget_search_makes_no_call_and_degrades_with_a_reason() -> None:
    search = Search([_hit(1)])
    web = _web(search, budget=_budget(QuotaStore(), subject=1))

    first = await web.find("version", owner="user-1")
    second = await web.find("another question", owner="user-1")

    assert first.sources and len(search.calls) == 1
    assert second.degraded == (DEGRADED_WEB_BUDGET,) and not second.sources


async def test_a_cache_hit_is_free_even_when_the_budget_is_spent() -> None:
    search = Search([_hit(1)])
    store = QuotaStore()
    web = _web(search, budget=_budget(store, subject=1), cache=TtlCache())
    await web.find("version", owner="user-1")

    again = await web.find("version", owner="user-1")

    assert again.sources and len(search.calls) == 1
    assert sum(store.counts.values()) == 2


@pytest.mark.parametrize(
    "variant", ["  Current   VERSION ", "current version?", "Current, version!"]
)
async def test_near_identical_queries_share_one_cache_entry(variant: str) -> None:
    search = Search([_hit(1)])
    web = _web(search, cache=TtlCache())
    await web.find("current version")

    again = await web.find(variant)

    assert again.sources and len(search.calls) == 1


def test_the_cache_key_separates_tiers_by_their_domains() -> None:
    assert _cache_key("q", ("a.com",)) != _cache_key("q", ("a.com", "reddit.com"))
    assert _cache_key("Q  x", ("b.com", "a.com")) == _cache_key("q x", ("a.com", "b.com"))


async def test_canon_lookups_keep_a_longer_cache_ttl_than_news_and_theory() -> None:
    cache = TtlCache()
    web = _web(
        Search([_hit(1)]), cache=cache, cache_ttl_seconds=3_600, canon_cache_ttl_seconds=86_400
    )

    await web.find("canon one", reason=WebReason.DEFERRED)
    await web.find("news one", reason=WebReason.REQUIRED)
    await web.find("theory one", reason=WebReason.THEORY, wide=True)

    assert cache.ttls == [86_400, 3_600, 3_600]


async def test_metrics_count_calls_by_reason_results_and_latency_without_query_text() -> None:
    telemetry = Recorder()
    web = _web(Search([_hit(1)]), cache=TtlCache(), telemetry=telemetry)

    await web.find("secret question text", reason=WebReason.THEORY, wide=True)
    await web.find("secret question text", reason=WebReason.THEORY, wide=True)

    assert telemetry.outcomes(CounterSignal.WEB_SEARCH_CALLS) == ["theory"]
    assert telemetry.outcomes(CounterSignal.WEB_SEARCH_RESULTS) == ["ok", "cache_hit"]
    assert [signal for signal, _ in telemetry.timings] == [HistogramSignal.WEB_SEARCH_DURATION]
    recorded = [dims for _, dims in (*telemetry.counts, *telemetry.timings)]
    assert all("secret" not in str(dims) for dims in recorded)


async def test_metrics_record_budget_denials_and_timeouts() -> None:
    telemetry = Recorder()
    slow = _web(Search([_hit(1)], delay=1.0), telemetry=telemetry, timeout_seconds=0.02)
    await slow.find("version")
    limited = _web(
        Search([_hit(1)]), budget=_budget(QuotaStore(), per_minute=1), telemetry=telemetry
    )
    await limited.find("one", owner="u")
    await limited.find("two", owner="u")

    results = telemetry.outcomes(CounterSignal.WEB_SEARCH_RESULTS)
    assert "timeout" in results and "budget_global" in results
    timeout = (HistogramSignal.WEB_SEARCH_DURATION, TelemetryDimensions(outcome="timeout"))
    assert timeout in telemetry.timings


async def test_a_theory_turn_over_budget_answers_from_the_corpus_and_reports_it() -> None:
    search = Search([_hit(1)])
    service, composer = _service(
        Understander(QuestionType.LORE_THEORY, WebNeed.NONE),
        _web(search, budget=_budget(QuotaStore(), subject=1)),
    )
    await _run(service)

    events = await _run(service)

    assert events[-1].type == "turn.completed"
    assert DEGRADED_WEB_BUDGET in events[-1].data["degraded"]
    assert composer.calls[-1][2]["web"] == ()
    assert len(search.calls) == 1


async def test_a_required_turn_that_times_out_tells_the_client_web_timeout() -> None:
    service, _ = _service(
        Understander(QuestionType.META_CURRENT, WebNeed.REQUIRED),
        _web(Search([_hit(1)], delay=1.0), timeout_seconds=0.02, patient_timeout_seconds=0.02),
    )

    events = await _run(service)

    assert DEGRADED_WEB_TIMEOUT in events[-1].data["degraded"]


def test_the_provider_timeout_must_stay_below_the_outer_wait() -> None:
    values = settings.model_dump()

    assert Settings.model_validate(values).TAVILY_TIMEOUT_SECONDS < settings.ADV_WEB_TIMEOUT_SECONDS
    with pytest.raises(ValidationError):
        Settings.model_validate(
            {**values, "TAVILY_TIMEOUT_SECONDS": settings.ADV_WEB_TIMEOUT_SECONDS}
        )
