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
from app.domain.services.resona.appraisal import Strength, UserAct

LABEL_VALUES_BY_FIELD: Mapping[str, frozenset[str]] = {
    "reaction": frozenset(VALID_ARCHETYPES),
    "user_stance": frozenset(VALID_STANCES),
    "user_act": frozenset(act.value for act in UserAct),
    "strength": frozenset(level.value for level in Strength),
}
NUMERIC_FIELDS = ("intensity", "variance")


def record_sentiment_labels(
    telemetry: IOperationalTelemetry, sentiment: Mapping[str, Any]
) -> None:
    """Count each recognised label once and each unusable field as invalid; no free text leaves."""
    for field, allowed in LABEL_VALUES_BY_FIELD.items():
        if field not in sentiment:
            continue
        value = sentiment[field]
        if isinstance(value, str) and value in allowed:
            dimensions = TelemetryDimensions(field=field, value=value)
            telemetry.count(CounterSignal.RESONA_SENTIMENT_LABEL, dimensions)
        else:
            _count_invalid(telemetry, field)
    for field in NUMERIC_FIELDS:
        if field in sentiment and not _is_finite_number(sentiment[field]):
            _count_invalid(telemetry, field)


def _count_invalid(telemetry: IOperationalTelemetry, field: str) -> None:
    telemetry.count(CounterSignal.RESONA_SENTIMENT_INVALID, TelemetryDimensions(field=field))


def _is_finite_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)
