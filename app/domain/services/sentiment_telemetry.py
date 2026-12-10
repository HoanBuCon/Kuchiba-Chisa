"""Content-free counters for the sentiment labels a turn commits (MON-011, MON-013)."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

from app.domain.interfaces.observability import (
    CounterSignal,
    IOperationalTelemetry,
    TelemetryDimensions,
)
from app.domain.services.emotion_engine import VALID_ARCHETYPES, VALID_STANCES
from app.domain.services.resona.acts import (
    FALLBACK_REASONS,
    LABEL_REASON_KEY,
    LABEL_SOURCE_KEY,
    SOURCE_COMPOSER,
    SOURCE_FALLBACK,
    SOURCE_LABELLER,
    Strength,
    UserAct,
)

LABEL_VALUES_BY_FIELD: Mapping[str, frozenset[str]] = {
    "reaction": frozenset(VALID_ARCHETYPES),
    "user_stance": frozenset(VALID_STANCES),
    "user_act": frozenset(act.value for act in UserAct),
    "strength": frozenset(level.value for level in Strength),
}
NUMERIC_FIELDS = ("intensity", "variance")
LABEL_SOURCES = frozenset({SOURCE_LABELLER, SOURCE_COMPOSER, SOURCE_FALLBACK})


def record_sentiment_labels(
    telemetry: IOperationalTelemetry, sentiment: Mapping[str, Any]
) -> None:
    """Count each recognised label once and each unusable field as invalid; no free text leaves."""
    source = _label_source(sentiment)
    if source == SOURCE_FALLBACK:
        _count_invalid(telemetry, "user_act", source, _fallback_reason(sentiment))
    for field, allowed in LABEL_VALUES_BY_FIELD.items():
        if field not in sentiment:
            continue
        value = sentiment[field]
        if isinstance(value, str) and value in allowed:
            dimensions = TelemetryDimensions(field=field, value=value, source=source)
            telemetry.count(CounterSignal.RESONA_SENTIMENT_LABEL, dimensions)
        else:
            _count_invalid(telemetry, field, source)
    for field in NUMERIC_FIELDS:
        if field in sentiment and not _is_finite_number(sentiment[field]):
            _count_invalid(telemetry, field, source)


def _label_source(sentiment: Mapping[str, Any]) -> str | None:
    """Only the separate labeller sets a source; an unknown value is not passed on."""
    source = sentiment.get(LABEL_SOURCE_KEY)
    return source if isinstance(source, str) and source in LABEL_SOURCES else None


def _fallback_reason(sentiment: Mapping[str, Any]) -> str | None:
    reason = sentiment.get(LABEL_REASON_KEY)
    return reason if isinstance(reason, str) and reason in FALLBACK_REASONS else None


def _count_invalid(
    telemetry: IOperationalTelemetry,
    field: str,
    source: str | None = None,
    reason: str | None = None,
) -> None:
    dimensions = TelemetryDimensions(field=field, source=source, fallback_reason=reason)
    telemetry.count(CounterSignal.RESONA_SENTIMENT_INVALID, dimensions)


def _is_finite_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)
