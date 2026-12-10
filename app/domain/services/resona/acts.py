"""Behaviour labels the relationship and mood layers read from a turn's sentiment (EMO-001)."""

from __future__ import annotations

import math
from collections.abc import Mapping
from enum import StrEnum
from typing import Any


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


# Where a turn's labels came from; carried in the sentiment mapping for content-free telemetry.
LABEL_SOURCE_KEY = "label_source"
SOURCE_LABELLER = "labeller"
SOURCE_COMPOSER = "composer"
SOURCE_FALLBACK = "fallback"
# Why a turn fell back to no label; content-free, for telemetry only.
LABEL_REASON_KEY = "label_reason"
REASON_BUSY = "busy"
REASON_TIMEOUT = "timeout"
REASON_FAILED = "failed"
FALLBACK_REASONS = frozenset({REASON_BUSY, REASON_TIMEOUT, REASON_FAILED})

LORE_QUESTION = UserAct.LORE_QUESTION
CHITCHAT = UserAct.CHITCHAT
TEASE = UserAct.TEASE
AFFECTION = UserAct.AFFECTION
CONFIDE_SAD = UserAct.CONFIDE_SAD
VENT_OTHER = UserAct.VENT_OTHER
GOOD_NEWS = UserAct.GOOD_NEWS
APOLOGY = UserAct.APOLOGY
RUDE = UserAct.RUDE
BOUNDARY_PUSH = UserAct.BOUNDARY_PUSH

ACT_VALUES = frozenset(act.value for act in UserAct)
NEGATIVE_ACTS = frozenset({RUDE, BOUNDARY_PUSH})

STRENGTH_FACTORS: dict[str, float] = {Strength.LOW: 0.6, Strength.MEDIUM: 1.0, Strength.HIGH: 1.3}
DEFAULT_STRENGTH = Strength.MEDIUM

# The current schema has no behaviour label, so a stance maps to the closest act. A neutral
# turn is read as a lore question: the cautious choice, because that act is capped at T3/A3.
ACT_BY_STANCE = {
    "neutral": LORE_QUESTION,
    "playful": TEASE,
    "loving": AFFECTION,
    "vulnerable": CONFIDE_SAD,
    "hostile": RUDE,
}
LOW_INTENSITY_MAX = 0.4
HIGH_INTENSITY_MIN = 0.75


def strength_factor(strength: str) -> float:
    return STRENGTH_FACTORS.get(strength, STRENGTH_FACTORS[DEFAULT_STRENGTH])


def _strength_from_intensity(raw_intensity: Any) -> str:
    try:
        intensity = float(raw_intensity)
    except (TypeError, ValueError):
        return DEFAULT_STRENGTH
    if not math.isfinite(intensity):
        return DEFAULT_STRENGTH
    if intensity <= LOW_INTENSITY_MAX:
        return "low"
    return "high" if intensity >= HIGH_INTENSITY_MIN else DEFAULT_STRENGTH


def act_and_strength(sentiment: Mapping[str, Any]) -> tuple[str | None, str]:
    """The behaviour act (None when unreadable) and strength of a sentiment mapping."""
    act = sentiment.get("user_act") or ACT_BY_STANCE.get(str(sentiment.get("user_stance")))
    strength = sentiment.get("strength")
    if strength not in STRENGTH_FACTORS:
        strength = _strength_from_intensity(sentiment.get("intensity"))
    return (act if isinstance(act, str) else None), str(strength)


def appraisal_labels(sentiment: Mapping[str, Any]) -> tuple[UserAct, Strength] | None:
    """The model's `user_act` and strength, or None when the act is missing or unknown."""
    raw = sentiment.get("user_act")
    if not isinstance(raw, str) or raw not in ACT_VALUES:
        return None
    act = UserAct(raw)
    _, strength = act_and_strength(sentiment)
    return act, Strength(strength)
