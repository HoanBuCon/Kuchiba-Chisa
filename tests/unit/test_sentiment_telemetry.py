"""P0.4: sentiment label counters carry labels only, never content (MON-011, MON-013)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from app.domain.interfaces.observability import (
    CounterSignal,
    NoopOperationalTelemetry,
    TelemetryDimensions,
)
from app.domain.services.sentiment_telemetry import record_sentiment_labels
from app.infrastructure.database.repositories import turn_commit as turn_commit_module
from app.infrastructure.database.repositories.turn_commit import PostgresTurnCommit
from app.infrastructure.observability.otel import _DimensionLimiter

_LABEL = CounterSignal.RESONA_SENTIMENT_LABEL
_INVALID = CounterSignal.RESONA_SENTIMENT_INVALID


class _RecordingTelemetry(NoopOperationalTelemetry):
    def __init__(self) -> None:
        self.counted: list[tuple[CounterSignal, TelemetryDimensions]] = []

    def count(
        self, signal: CounterSignal, dimensions: TelemetryDimensions, amount: int = 1
    ) -> None:
        self.counted.append((signal, dimensions))


def _record(sentiment: dict[str, Any]) -> list[tuple[CounterSignal, TelemetryDimensions]]:
    telemetry = _RecordingTelemetry()
    record_sentiment_labels(telemetry, sentiment)
    return telemetry.counted


def test_valid_labels_are_counted_by_field_and_value() -> None:
    counted = _record(
        {"reaction": "calm_warmth", "user_stance": "loving", "intensity": 0.5, "variance": 0.0}
    )

    assert counted == [
        (_LABEL, TelemetryDimensions(field="reaction", value="calm_warmth")),
        (_LABEL, TelemetryDimensions(field="user_stance", value="loving")),
    ]


def test_unknown_labels_and_non_finite_numbers_count_as_invalid_without_the_value() -> None:
    counted = _record(
        {
            "reaction": "make me a sandwich",
            "user_stance": 7,
            "intensity": float("nan"),
            "variance": float("inf"),
        }
    )

    assert counted == [
        (_INVALID, TelemetryDimensions(field="reaction")),
        (_INVALID, TelemetryDimensions(field="user_stance")),
        (_INVALID, TelemetryDimensions(field="intensity")),
        (_INVALID, TelemetryDimensions(field="variance")),
    ]
    assert all(dimensions.value is None for _, dimensions in counted)


def test_absent_fields_are_not_counted() -> None:
    assert _record({}) == []


def test_exported_attributes_only_carry_allowlisted_label_values() -> None:
    attributes = _DimensionLimiter().attributes(
        TelemetryDimensions(field="reaction", value="the user's private sentence")
    )

    assert attributes == {"chisa.field": "reaction", "chisa.value": "other"}


def test_invalid_numeric_fields_keep_their_name_when_exported() -> None:
    attributes = _DimensionLimiter().attributes(TelemetryDimensions(field="intensity"))

    assert attributes == {"chisa.field": "intensity"}


@pytest.mark.asyncio
async def test_commit_counts_labels_once_for_a_stored_turn_and_not_for_a_lost_race(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    telemetry = _RecordingTelemetry()
    results = iter([SimpleNamespace(rowcount=1), SimpleNamespace(rowcount=0)])

    class _Session:
        async def execute(self, statement: object) -> SimpleNamespace:
            return next(results)

        async def commit(self) -> None:
            return None

    class _Context:
        async def __aenter__(self) -> _Session:
            return _Session()

        async def __aexit__(self, *exc: object) -> None:
            return None

    async def _no_emotion_move(*args: object) -> None:
        return None

    monkeypatch.setattr(turn_commit_module, "turn_insert", lambda record: record)
    monkeypatch.setattr(PostgresTurnCommit, "_move_emotion", _no_emotion_move)
    commit = PostgresTurnCommit(_Context, telemetry=telemetry)
    sentiment = {"reaction": "cheerful_joy", "user_stance": "playful"}

    await commit.commit(SimpleNamespace(question="hi"), "owner", sentiment)  # type: ignore[arg-type]
    await commit.commit(SimpleNamespace(question="hi"), "owner", sentiment)  # type: ignore[arg-type]

    assert len(telemetry.counted) == 2


def test_v2_act_and_strength_labels_are_counted_and_allowlisted() -> None:
    counted = _record({"user_act": "vent_other", "strength": "medium"})
    limiter = _DimensionLimiter()

    assert counted == [
        (_LABEL, TelemetryDimensions(field="user_act", value="vent_other")),
        (_LABEL, TelemetryDimensions(field="strength", value="medium")),
    ]
    assert [limiter.attributes(dimensions)["chisa.value"] for _, dimensions in counted] == [
        "vent_other",
        "medium",
    ]


def test_unknown_v2_labels_count_as_invalid_without_the_value() -> None:
    counted = _record({"user_act": "flirt", "strength": 3})

    assert counted == [
        (_INVALID, TelemetryDimensions(field="user_act")),
        (_INVALID, TelemetryDimensions(field="strength")),
    ]
