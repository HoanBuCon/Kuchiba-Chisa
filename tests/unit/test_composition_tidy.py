"""Pins the values the composition root derives from settings (EMO-001, ADV-004)."""

from __future__ import annotations

from typing import Any, cast

import pytest

from app.application import dependencies
from app.config.settings import Settings, settings
from app.domain.services.resona.turn_update import ResonaFlags

SWITCHES = (
    "RESONA_V3_DECAY_ON_READ",
    "RESONA_V3_RELATIONSHIP",
    "RESONA_V3_MOOD",
    "RESONA_V3_APPRAISAL",
)


def _default(name: str) -> Any:
    return Settings.model_fields[name].get_default(call_default_factory=True)


def _use_defaults(monkeypatch: pytest.MonkeyPatch, *names: str) -> None:
    for name in names:
        monkeypatch.setattr(settings, name, _default(name))


def test_production_defaults_turn_every_resona_switch_on(monkeypatch) -> None:
    _use_defaults(monkeypatch, *SWITCHES)
    assert dependencies._resona_flags() == ResonaFlags(
        decay_on_read=True, relationship_on=True, mood_on=True, appraisal_enabled=True
    )


@pytest.mark.parametrize("off", SWITCHES)
def test_each_switch_reaches_only_its_own_flag(monkeypatch, off: str) -> None:
    _use_defaults(monkeypatch, *SWITCHES)
    monkeypatch.setattr(settings, off, False)
    flags = dependencies._resona_flags()
    values = (
        flags.decay_on_read,
        flags.relationship_on,
        flags.mood_on,
        flags.appraisal_enabled,
    )
    assert values == tuple(name != off for name in SWITCHES)


def test_no_appraisal_service_when_appraisal_is_off() -> None:
    assert dependencies._turn_appraisal(cast(Any, None), None, ResonaFlags()) is None


def test_rerank_thresholds_keep_their_calibrated_values() -> None:
    assert _default("RERANKER_MIN_SCORE_JINA") == 0.20
    assert _default("RERANKER_MIN_SCORE_LOCAL") == -0.5
    assert dependencies.RERANK_MIN_SCORES == {
        "jina": settings.RERANKER_MIN_SCORE_JINA,
        "local": settings.RERANKER_MIN_SCORE_LOCAL,
    }
