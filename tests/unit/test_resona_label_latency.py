"""MON-013, EMO-002: the label call's latency is a content-free histogram by lane and source."""

from __future__ import annotations

from typing import Any

from app.domain.interfaces.llm_provider import (
    LLMCallBudget,
    LLMInvalidResponseError,
    LLMResponse,
    StructuredPrompt,
)
from app.domain.interfaces.observability import (
    HistogramSignal,
    NoopOperationalTelemetry,
    TelemetryDimensions,
)
from app.domain.services.emotion_labeller import EmotionLabeller
from app.domain.services.resona.acts import SOURCE_FALLBACK, SOURCE_LABELLER
from app.infrastructure.observability.otel import _DimensionLimiter

SECRET_MESSAGE = "secret-message-text"


class _Telemetry(NoopOperationalTelemetry):
    def __init__(self) -> None:
        self.observed: list[tuple[HistogramSignal, float, TelemetryDimensions]] = []

    def observe(
        self, signal: HistogramSignal, value_seconds: float, dimensions: TelemetryDimensions
    ) -> None:
        self.observed.append((signal, value_seconds, dimensions))


class _LLM:
    def __init__(self, outcome: Any) -> None:
        self._outcome = outcome

    async def generate(self, prompt: StructuredPrompt) -> LLMResponse:
        prompt.call_budget.reserve()
        if isinstance(self._outcome, Exception):
            raise self._outcome
        return LLMResponse(raw_content="{}", parsed=self._outcome)


async def _label(outcome: Any, lane: str | None) -> _Telemetry:
    telemetry = _Telemetry()
    labeller = EmotionLabeller(_LLM(outcome), telemetry=telemetry)
    await labeller.label(SECRET_MESSAGE, None, LLMCallBudget(max_calls=2), lane)
    return telemetry


async def test_a_label_records_its_latency_by_lane_with_the_labeller_source() -> None:
    telemetry = await _label({"user_act": "rude", "strength": "high"}, "companion")

    [(signal, seconds, dimensions)] = telemetry.observed
    assert signal is HistogramSignal.RESONA_LABEL_DURATION
    assert seconds >= 0
    assert (dimensions.lane, dimensions.source) == ("companion", SOURCE_LABELLER)


async def test_a_failed_label_records_the_fallback_source() -> None:
    telemetry = await _label(LLMInvalidResponseError("bad json"), "advanced")

    [(_, _, dimensions)] = telemetry.observed
    assert (dimensions.lane, dimensions.source) == ("advanced", SOURCE_FALLBACK)


async def test_no_telemetry_is_a_silent_no_op() -> None:
    labeller = EmotionLabeller(_LLM({"user_act": "rude", "strength": "low"}))

    outcome = await labeller.label("hi", None, LLMCallBudget(max_calls=2))

    assert outcome.labels is not None


async def test_only_allowlisted_dimensions_and_no_content_leave() -> None:
    telemetry = await _label({"user_act": "rude", "strength": "high"}, "companion")

    [(_, _, dimensions)] = telemetry.observed
    exported = _DimensionLimiter().attributes(dimensions)
    assert exported == {"chisa.lane": "companion", "chisa.source": SOURCE_LABELLER}
    assert SECRET_MESSAGE not in repr(telemetry.observed)
