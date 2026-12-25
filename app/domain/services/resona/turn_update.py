"""One turn's emotion mutation, with the RESONA v2 relationship and mood layers behind flags."""

from __future__ import annotations

import time
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any

from app.domain.entities.emotion import EMOTION_DIMENSIONS, EmotionMutation, EmotionState
from app.domain.services.emotion_engine import EmotionEngine
from app.domain.services.resona import acts, appraisal, mood, relationship, sitting
from app.domain.services.resona.bounds import clamp
from app.domain.services.resona.intimacy import intimacy_tier
from app.domain.services.resona.posture import DirectiveKey
from app.domain.services.state_manager import Directive, StateManager

# Only the hour of day reaches the circadian block, which never changes a directive's key.
_REFERENCE_NOW = datetime(2000, 1, 1, 12, 0)
_MS_PER_SECOND = 1000


def pick_directive(emotion: EmotionState) -> Directive:
    """The behavioural directive the prompt would carry for this state under the v3 rules."""
    rules = emotion.read_with(posture_rules=True)
    return StateManager.get_directive(rules, emotion.attachment, 0.0, _REFERENCE_NOW)


def pick_directive_key(emotion: EmotionState) -> DirectiveKey:
    return pick_directive(emotion).key


def hold_for_read(emotion: EmotionState) -> EmotionState:
    """The state to show the prompt: v3 posture rules, with hysteresis near a directive's edge."""
    shown = emotion.read_with(posture_rules=True)
    held = mood.hold_directive(shown, emotion.last_directive, pick_directive_key)
    # The nudge only steadies wording; it must never move how close Chisa lets Senpai get.
    return held if intimacy_tier(held) == intimacy_tier(shown) else shown


@dataclass(frozen=True, slots=True)
class ResonaFlags:
    """The RESONA flags a read or a turn's mutation depends on (EMO-001, EMO-009)."""

    decay_on_read: bool = False
    relationship_on: bool = False
    mood_on: bool = False
    appraisal_enabled: bool = False


def read_state(
    engine: EmotionEngine, stored: EmotionState, flags: ResonaFlags, now_ms: int | None = None
) -> EmotionState:
    """The state as it stands now (EMO-009); a read never rewrites the stored row."""
    current = engine.decayed(stored, now_ms) if flags.decay_on_read else stored
    return hold_for_read(current) if flags.mood_on else current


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


def _directive_after(stored: EmotionState, moved: EmotionState, fields: Mapping[str, Any]) -> str:
    """Key of the directive the next prompt will show, with hysteresis against the last one."""
    settled = replace(
        moved,
        trust=clamp(stored.trust + fields["trust"]),
        attachment=clamp(stored.attachment + fields["attachment"]),
        negative_ratio=clamp(stored.negative_ratio + fields.get("negative_ratio", 0.0)),
        mood_valence=max(-1.0, min(1.0, stored.mood_valence + fields["mood_valence"])),
    )
    held = mood.hold_directive(settled, stored.last_directive, pick_directive_key)
    return pick_directive_key(held).value


def _engine_deltas(
    engine: EmotionEngine, state: EmotionState, sentiment: Mapping[str, Any], now: int
) -> dict[str, Any]:
    delta = engine.update(state, sentiment_analysis=dict(sentiment), now_ms=now)
    return {name: getattr(delta, name) for name in EMOTION_DIMENSIONS}


def _appraised_deltas(
    engine: EmotionEngine,
    state: EmotionState,
    labels: tuple[acts.UserAct, acts.Strength] | None,
    now: int,
    message: str | None,
) -> dict[str, Any]:
    """Decay to now, then add the appraised stimulus; unreadable labels only decay (EMO-002)."""
    relaxed = engine.decayed(state, now)
    stimulus = appraisal.appraise(relaxed, *labels, message=message) if labels else None
    deltas: dict[str, Any] = {}
    for name in EMOTION_DIMENSIONS:
        added = getattr(stimulus, name) if stimulus else 0.0
        moved = clamp(getattr(relaxed, name) + added)
        deltas[name] = moved - getattr(state, name)
        setattr(state, name, moved)
    state.updated_at = now
    return deltas


def build_mutation(
    engine: EmotionEngine,
    state: EmotionState,
    sentiment: Mapping[str, Any],
    *,
    relationship_on: bool = False,
    mood_on: bool = False,
    appraisal_on: bool = False,
    message: str | None = None,
    now_ms: int | None = None,
) -> EmotionMutation:
    """Apply a turn to state in place and return the mutation to persist.

    With every flag off this is the legacy mutation: the engine's eight deltas and nothing else.
    With appraisal on, the model's `user_act` and strength drive the deltas; the message is only
    matched for crisis wording and never stored.
    """
    now = int(time.time() * _MS_PER_SECOND) if now_ms is None else now_ms
    stored = replace(state)
    reunion = sitting.reunion_fields(stored, now)
    if appraisal_on:
        labels = acts.appraisal_labels(sentiment)
        fields = _appraised_deltas(engine, state, labels, now, message)
        act: str | None = labels[0] if labels else None
        strength: str = labels[1] if labels else acts.DEFAULT_STRENGTH
    else:
        fields = _engine_deltas(engine, state, sentiment, now)
        act, strength = acts.act_and_strength(sentiment)
    fields.update(reunion)
    if not (relationship_on or mood_on):
        return EmotionMutation(**fields)
    elapsed_sec = relationship.elapsed_seconds(stored.updated_at, now)
    if relationship_on:
        relaxed = engine.decayed(stored, now)
        event = relationship.BondEvent(act, strength, relaxed.irritation, relaxed.mood_valence)
        fields.update(_bond_fields(stored, event, elapsed_sec))
    if mood_on:
        moved = mood.advance_mood(stored.mood_valence, act, strength, elapsed_sec)
        fields["mood_valence"] = moved - stored.mood_valence
        fields["last_directive"] = _directive_after(stored, state, fields)
    return EmotionMutation(**fields)


def apply_in_memory(
    stored: EmotionState, mutation: EmotionMutation, updated_at: int
) -> EmotionState:
    """In-memory twin of SqlAlchemyEmotionRepository.apply_mutation, clamps and peaks included."""
    values: dict[str, Any] = {
        name: clamp(getattr(stored, name) + getattr(mutation, name)) for name in EMOTION_DIMENSIONS
    }
    for name in ("bond_bucket_trust", "bond_bucket_attachment", "negative_ratio"):
        values[name] = clamp(getattr(stored, name) + getattr(mutation, name))
    values["mood_valence"] = max(-1.0, min(1.0, stored.mood_valence + mutation.mood_valence))
    for peak in ("trust_peak", "attachment_peak"):
        candidate = getattr(mutation, peak)
        if candidate is not None:
            values[peak] = max(getattr(stored, peak), candidate)
    for name in ("last_directive", "reunion_absence_hours", "reunion_messages"):
        absolute = getattr(mutation, name)
        if absolute is not None:
            values[name] = absolute
    values["updated_at"] = max(stored.updated_at, updated_at)
    return replace(stored, **values)


def appraised_view(
    engine: EmotionEngine,
    stored: EmotionState,
    sentiment: Mapping[str, Any] | None,
    flags: ResonaFlags,
    *,
    now_ms: int | None = None,
    message: str | None = None,
) -> EmotionState:
    """The state the next turn would read if this turn's labels were already committed.

    It is an in-memory preview and never persisted (EMO-009); the commit stays single (EMO-003).
    It keeps the stored `updated_at`, which the reunion greeting measures the absence from.
    """
    now = int(time.time() * _MS_PER_SECOND) if now_ms is None else now_ms
    if not sentiment or acts.appraisal_labels(sentiment) is None:
        return read_state(engine, stored, flags, now)
    working = replace(stored)
    mutation = build_mutation(
        engine,
        working,
        sentiment,
        relationship_on=flags.relationship_on,
        mood_on=flags.mood_on,
        appraisal_on=True,
        message=message,
        now_ms=now,
    )
    moved = apply_in_memory(stored, mutation, working.updated_at)
    shown = hold_for_read(moved) if flags.mood_on else moved
    return replace(shown, updated_at=stored.updated_at)
