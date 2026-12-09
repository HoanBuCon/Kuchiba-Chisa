"""Deterministic appraisal of a labelled user act into an emotion delta (EMO-001, EMO-002)."""

from __future__ import annotations

from enum import StrEnum

from app.domain.entities.emotion import EmotionState
from app.domain.services.emotion_engine import ARCHETYPE_PROFILES, EmotionDelta
from app.domain.services.guardrails.safety_boundaries import CRISIS_SIGNS


class UserAct(StrEnum):
    LORE_QUESTION = "lore_question"
    CHITCHAT = "chitchat"
    TEASE = "tease"
    AFFECTION = "affection"
    CONFIDE_SAD = "confide_sad"
    VENT_OTHER = "vent_other"
    GOOD_NEWS = "good_news"
    APOLOGY = "apology"
    RUDE = "rude"
    BOUNDARY_PUSH = "boundary_push"


class Strength(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


CHANNEL_DELTA_CAP = 0.30
TRUST_DELTA_CAP = 0.12
ATTACHMENT_DELTA_CAP = 0.05

IMMEDIATE_WEIGHT = {Strength.LOW: 0.35, Strength.MEDIUM: 0.60, Strength.HIGH: 0.85}
RELATION_FACTOR = {Strength.LOW: 0.6, Strength.MEDIUM: 1.0, Strength.HIGH: 1.3}

# (trust, attachment) gain per turn at medium strength, before the strength factor.
RELATION_GAIN: dict[UserAct, tuple[float, float]] = {
    UserAct.LORE_QUESTION: (0.004, 0.004),
    UserAct.CHITCHAT: (0.006, 0.008),
    UserAct.TEASE: (0.008, 0.014),
    UserAct.AFFECTION: (0.012, 0.022),
    UserAct.CONFIDE_SAD: (0.016, 0.024),
    UserAct.VENT_OTHER: (0.016, 0.024),
    UserAct.GOOD_NEWS: (0.008, 0.014),
    UserAct.APOLOGY: (0.004, 0.004),
}
# (trust, attachment) loss per turn at medium strength, before escalation and ratio.
RELATION_PENALTY: dict[UserAct, tuple[float, float]] = {
    UserAct.RUDE: (0.04, 0.015),
    UserAct.BOUNDARY_PUSH: (0.02, 0.0),
}
HOSTILE_ACTS = frozenset(RELATION_PENALTY)

TRUST_FULL_ATTACHMENT = 0.6
NEUTRAL_CAP = 0.68
NEGATIVE_RATIO_SATURATION = 0.35
MIN_RATIO_FACTOR = 0.2
LONE_RUDE_RATIO = 0.2
SHIELD_TRUST = 0.75
GUARDED_TRUST = 0.35
GUARDED_MOOD = -0.3
POUT_ATTACHMENT = 0.45
REPAIR_IRRITATION = 0.2
REPAIR_TRUST_GAIN = 0.04
REPAIR_IRRITATION_RELIEF = 0.5
GUARDED_TEASE_IRRITATION_BOOST = 1.5
INHIBITION_FLOOR = 0.15
INHIBITION_RATE = 0.5
IRRITATION_ESCALATION = 2.0

MOOD_CHANNELS = ("joy", "sadness", "shyness", "curiosity", "comfort", "irritation")

# Legacy (reaction, user_stance) per act so evals and telemetry can compare with v1 labels.
LEGACY_LABELS: dict[UserAct, tuple[str, str]] = {
    UserAct.LORE_QUESTION: ("neutral", "neutral"),
    UserAct.CHITCHAT: ("calm_warmth", "neutral"),
    UserAct.TEASE: ("playful_pout", "playful"),
    UserAct.AFFECTION: ("flustered_affection", "loving"),
    UserAct.CONFIDE_SAD: ("melancholic_care", "vulnerable"),
    UserAct.VENT_OTHER: ("melancholic_care", "vulnerable"),
    UserAct.GOOD_NEWS: ("cheerful_joy", "loving"),
    UserAct.APOLOGY: ("calm_warmth", "neutral"),
    UserAct.RUDE: ("guarded_cold", "hostile"),
    UserAct.BOUNDARY_PUSH: ("guarded_cold", "hostile"),
}


def legacy_labels(user_act: UserAct) -> tuple[str, str]:
    """The v1 (reaction, user_stance) pair an act corresponds to."""
    return LEGACY_LABELS[user_act]


def choose_archetype(state: EmotionState, user_act: UserAct, strength: Strength) -> str:
    """Pick Chisa's reaction from the act and the relationship, so one act lands differently."""
    if user_act is UserAct.AFFECTION:
        return "calm_warmth" if state.trust < GUARDED_TRUST else "flustered_affection"
    if user_act is UserAct.TEASE:
        return _tease_archetype(state)
    if user_act is UserAct.RUDE:
        return _rude_archetype(state, strength)
    return LEGACY_LABELS[user_act][0]


def _is_guarded(state: EmotionState) -> bool:
    return state.trust < GUARDED_TRUST or state.mood_valence < GUARDED_MOOD


def _tease_archetype(state: EmotionState) -> str:
    if _is_guarded(state) or state.attachment < POUT_ATTACHMENT:
        return "playful_pout"
    return "flustered_affection"


def _rude_archetype(state: EmotionState, strength: Strength) -> str:
    lone = state.negative_ratio < LONE_RUDE_RATIO
    if lone and state.trust >= SHIELD_TRUST and strength is Strength.LOW:
        return "playful_pout"
    return "guarded_cold"


def appraise(
    state: EmotionState,
    user_act: UserAct,
    strength: Strength,
    message: str | None = None,
) -> EmotionDelta:
    """Return this turn's stimulus delta; the message is only matched, never kept (MON-013)."""
    user_act, strength = _apply_overrides(user_act, strength, message)
    archetype = choose_archetype(state, user_act, strength)
    delta = EmotionDelta(reaction=archetype, user_stance=LEGACY_LABELS[user_act][1])
    delta.intensity = IMMEDIATE_WEIGHT[strength]
    _add_channel_stimulus(delta, state, archetype, user_act, strength)
    _inhibit_joy_and_sadness(delta, state)
    delta.trust, delta.attachment = _relation_delta(state, user_act, strength)
    _cap_deltas(delta)
    return delta


def _apply_overrides(
    user_act: UserAct, strength: Strength, message: str | None
) -> tuple[UserAct, Strength]:
    if message is not None and CRISIS_SIGNS.search(message):
        return UserAct.CONFIDE_SAD, Strength.HIGH
    if user_act is UserAct.BOUNDARY_PUSH and strength is Strength.HIGH:
        return user_act, Strength.MEDIUM
    return user_act, strength


def _add_channel_stimulus(
    delta: EmotionDelta,
    state: EmotionState,
    archetype: str,
    user_act: UserAct,
    strength: Strength,
) -> None:
    profile = ARCHETYPE_PROFILES[archetype]
    weight = IMMEDIATE_WEIGHT[strength]
    for channel in MOOD_CHANNELS:
        stimulus = profile[channel] * weight
        if channel == "irritation" and user_act is UserAct.TEASE and _is_guarded(state):
            stimulus *= GUARDED_TEASE_IRRITATION_BOOST
        current = getattr(state, channel)
        headroom = 1.0 - current if stimulus >= 0 else current
        setattr(delta, channel, stimulus * headroom)
    if user_act is UserAct.APOLOGY and state.irritation > REPAIR_IRRITATION:
        delta.irritation = -state.irritation * REPAIR_IRRITATION_RELIEF


def _inhibit_joy_and_sadness(delta: EmotionDelta, state: EmotionState) -> None:
    joy = state.joy + delta.joy
    sadness = state.sadness + delta.sadness
    if joy > INHIBITION_FLOOR and sadness > INHIBITION_FLOOR:
        inhibition = min(joy, sadness) * INHIBITION_RATE
        delta.joy -= inhibition
        delta.sadness -= inhibition


def _relation_delta(
    state: EmotionState, user_act: UserAct, strength: Strength
) -> tuple[float, float]:
    if user_act in HOSTILE_ACTS:
        return _relation_loss(state, user_act, strength)
    return _relation_gain(state, user_act, strength)


def _relation_gain(
    state: EmotionState, user_act: UserAct, strength: Strength
) -> tuple[float, float]:
    if user_act is UserAct.LORE_QUESTION and max(state.trust, state.attachment) >= NEUTRAL_CAP:
        return 0.0, 0.0
    trust_gain, attachment_gain = RELATION_GAIN[user_act]
    factor = RELATION_FACTOR[strength]
    attachment_gate = min(1.0, state.trust / TRUST_FULL_ATTACHMENT)
    trust = trust_gain * factor
    if user_act is UserAct.APOLOGY and state.irritation > REPAIR_IRRITATION:
        trust += REPAIR_TRUST_GAIN
    return trust, attachment_gain * factor * attachment_gate


def _relation_loss(
    state: EmotionState, user_act: UserAct, strength: Strength
) -> tuple[float, float]:
    trust_loss, attachment_loss = RELATION_PENALTY[user_act]
    ratio = max(MIN_RATIO_FACTOR, min(1.0, state.negative_ratio / NEGATIVE_RATIO_SATURATION))
    escalation = 1.0 + IRRITATION_ESCALATION * state.irritation
    scale = RELATION_FACTOR[strength] * escalation * ratio
    return -trust_loss * scale, -attachment_loss * scale


def _cap_deltas(delta: EmotionDelta) -> None:
    for channel in MOOD_CHANNELS:
        setattr(delta, channel, _clamp(getattr(delta, channel), CHANNEL_DELTA_CAP))
    delta.trust = _clamp(delta.trust, TRUST_DELTA_CAP)
    delta.attachment = _clamp(delta.attachment, ATTACHMENT_DELTA_CAP)


def _clamp(value: float, limit: float) -> float:
    return max(-limit, min(limit, value))
