"""Behaviour labels the relationship and mood layers read from a turn's sentiment (EMO-001)."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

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

NEGATIVE_ACTS = frozenset({RUDE, BOUNDARY_PUSH})

STRENGTH_FACTORS = {"low": 0.6, "medium": 1.0, "high": 1.3}
DEFAULT_STRENGTH = "medium"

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
