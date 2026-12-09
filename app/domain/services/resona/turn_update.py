"""One turn's emotion mutation, with the RESONA v2 relationship and mood layers behind flags."""

from __future__ import annotations

import time
from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime
from typing import Any

from app.domain.entities.emotion import EMOTION_DIMENSIONS, EmotionMutation, EmotionState
from app.domain.services.emotion_engine import EmotionEngine
from app.domain.services.resona import acts, mood, relationship
from app.domain.services.resona.intimacy import intimacy_tier
from app.domain.services.state_manager import StateManager

# Only the hour of day reaches the circadian block, which never changes a directive's key.
_REFERENCE_NOW = datetime(2000, 1, 1, 12, 0)
_MS_PER_SECOND = 1000


def pick_directive(emotion: EmotionState) -> str:
    """The behavioural directive text the prompt would carry for this state."""
    return StateManager.get_unified_directive(emotion, emotion.attachment, 0.0, _REFERENCE_NOW)


def hold_for_read(emotion: EmotionState) -> EmotionState:
    """The state to show the prompt: hysteresis keeps the last directive near its edge."""
    held = mood.hold_directive(emotion, emotion.last_directive, pick_directive)
    # The nudge only steadies wording; it must never move how close Chisa lets Senpai get.
    return held if intimacy_tier(held) == intimacy_tier(emotion) else emotion


def _bond_fields(
    stored: EmotionState, event: relationship.BondEvent, elapsed_sec: float
) -> dict[str, Any]:
    before = relationship.bond_from_state(stored)
    after = relationship.advance_bond(before, event, elapsed_sec)
    return {
        "trust": after.trust - before.trust,
        "attachment": after.attachment - before.attachment,
        "trust_peak": after.trust_peak,
        "attachment_peak": after.attachment_peak,
        "bond_bucket_trust": after.bucket_trust - before.bucket_trust,
        "bond_bucket_attachment": after.bucket_attachment - before.bucket_attachment,
        "negative_ratio": after.negative_ratio - before.negative_ratio,
    }


def _clamped(value: float) -> float:
    return max(0.0, min(1.0, value))


def _directive_after(stored: EmotionState, moved: EmotionState, fields: Mapping[str, Any]) -> str:
    """Key of the directive the next prompt will show, with hysteresis against the last one."""
    settled = replace(
        moved,
        trust=_clamped(stored.trust + fields["trust"]),
        attachment=_clamped(stored.attachment + fields["attachment"]),
    )
    held = mood.hold_directive(settled, stored.last_directive, pick_directive)
    return mood.directive_key(pick_directive(held))


def build_mutation(
    engine: EmotionEngine,
    state: EmotionState,
    sentiment: Mapping[str, Any],
    *,
    relationship_on: bool = False,
    mood_on: bool = False,
    now_ms: int | None = None,
) -> EmotionMutation:
    """Apply a turn to state in place and return the mutation to persist.

    With both flags off this is the legacy mutation: the engine's eight deltas and nothing else.
    """
    now = int(time.time() * _MS_PER_SECOND) if now_ms is None else now_ms
    stored = replace(state)
    delta = engine.update(state, sentiment_analysis=dict(sentiment), now_ms=now)
    fields: dict[str, Any] = {name: getattr(delta, name) for name in EMOTION_DIMENSIONS}
    if not (relationship_on or mood_on):
        return EmotionMutation(**fields)
    act, strength = acts.act_and_strength(sentiment)
    elapsed_sec = relationship.elapsed_seconds(stored.updated_at, now)
    if relationship_on:
        irritation = engine.decayed(stored, now).irritation
        event = relationship.BondEvent(act, strength, irritation)
        fields.update(_bond_fields(stored, event, elapsed_sec))
    if mood_on:
        moved = mood.advance_mood(stored.mood_valence, act, strength, elapsed_sec)
        fields["mood_valence"] = moved - stored.mood_valence
        fields["last_directive"] = _directive_after(stored, state, fields)
    return EmotionMutation(**fields)
