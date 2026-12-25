"""ADV-013: web searches are cached by normalized key (results only), measured and reported."""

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
from app.domain.services.knowledge.understanding import QuestionType, WebNeed
from app.domain.services.knowledge.web_context import (
    DEGRADED_WEB_TIMEOUT,
    WebContext,
    WebReason,
    WebSettings,
    _cache_key,
)
from tests.support.fakes import MemoryJsonCache
from tests.unit.knowledge.test_advanced_web import (
    ALLOWED,
    Search,
    Understander,
    _hit,
    _run,
    _service,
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


class TtlCache(MemoryJsonCache):
    def __init__(self) -> None:
        super().__init__()
        self.ttls: list[int | None] = []

    async def set_json(self, key, value, ttl=None):  # type: ignore[no-untyped-def]
        self.ttls.append(ttl)
        await super().set_json(key, value, ttl)


def _web(search, *, cache=None, telemetry=None, **settings_kw) -> WebContext:  # type: ignore[no-untyped-def]
    web_settings = WebSettings(ALLOWED, **settings_kw)
    return WebContext(cast(Any, search), web_settings, cache=cast(Any, cache), telemetry=telemetry)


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


async def test_a_timeout_is_counted_and_timed() -> None:
    telemetry = Recorder()
    web = _web(Search([_hit(1)], delay=1.0), telemetry=telemetry, timeout_seconds=0.02)

    await web.find("version")

    assert telemetry.outcomes(CounterSignal.WEB_SEARCH_RESULTS) == ["timeout"]
    timeout = (HistogramSignal.WEB_SEARCH_DURATION, TelemetryDimensions(outcome="timeout"))
    assert timeout in telemetry.timings


async def test_the_cache_holds_only_search_results_never_a_composed_answer() -> None:
    cache = TtlCache()
    web = _web(Search([_hit(1)]), cache=cache)

    await web.find("current version")

    ((_, stored),) = cache.store.items()
    assert stored == [[_hit(1).url, _hit(1).title, _hit(1).snippet]]


async def test_a_cache_hit_still_gets_a_freshly_composed_answer() -> None:
    cache = TtlCache()
    search = Search([_hit(1)])
    service, composer = _service(
        Understander(QuestionType.META_CURRENT, WebNeed.REQUIRED), _web(search, cache=cache)
    )

    await _run(service)
    await _run(service)

    assert len(search.calls) == 1
    assert len(composer.calls) == 2
    assert all(len(call[2]["web"]) == 1 for call in composer.calls)
