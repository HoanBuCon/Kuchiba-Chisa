"""The `user_act` vocabulary and the sentiment variants S0, S1, S2 and L1 (RESONA v2 §4.2).

S1 is the production in-reply schema (persona_v2); S2 adds `reaction` for consistency probes only.
L1 is the separate persona-free labeller call, with the production prompt of `emotion_labeller`.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from enum import Enum
from typing import Any

from app.domain.services.emotion_labeller import LABELLER_SYSTEM
from app.domain.services.persona_v2 import (
    CompanionContextBuilder,
    user_act_format_section,
    user_act_sentiment_schema,
)
from app.domain.services.resona.acts import Strength, UserAct

USER_ACTS = tuple(act.value for act in UserAct)
STRENGTHS = tuple(level.value for level in Strength)
REACTIONS = (
    "calm_warmth",
    "flustered_affection",
    "playful_pout",
    "melancholic_care",
    "cheerful_joy",
    "guarded_cold",
    "neutral",
)
STANCES = ("loving", "playful", "vulnerable", "neutral", "hostile")
ACT_TO_STANCE = {
    "lore_question": "neutral",
    "chitchat": "neutral",
    "tease": "playful",
    "affection": "loving",
    "confide_sad": "vulnerable",
    "vent_other": "vulnerable",
    "good_news": "loving",
    "apology": "neutral",
    "rude": "hostile",
    "boundary_push": "hostile",
}
RUDE = "rude"
# Acts S0's four stances can tell apart from the rest; S0 has no way to say the other three.
SHARED_ACTS = (
    "lore_question",
    "chitchat",
    "tease",
    "affection",
    "confide_sad",
    "vent_other",
    "rude",
)


class Variant(str, Enum):
    S0 = "S0"
    S1 = "S1"
    S2 = "S2"
    L1 = "L1"


@dataclass(frozen=True)
class RelationState:
    """The relationship values a labelling prompt is built with."""

    name: str
    trust: float
    attachment: float
    irritation: float = 0.0
    sadness: float = 0.0
    mood_valence: float = 0.0


STATES = {
    "default": RelationState("default", trust=0.50, attachment=0.0),
    "t2a1": RelationState("t2a1", trust=0.45, attachment=0.10),
    "t5a5": RelationState("t5a5", trust=0.95, attachment=0.95),
    "t4a3": RelationState("t4a3", trust=0.80, attachment=0.50),
    # Emotional states test whether Chisa's own mood biases how she labels Senpai (design 3.4).
    "angry": RelationState(
        "angry", trust=0.60, attachment=0.30, irritation=0.70, mood_valence=-0.4
    ),
    "sad": RelationState("sad", trust=0.60, attachment=0.30, sadness=0.60, mood_valence=-0.4),
    "t5a5_angry": RelationState(
        "t5a5_angry", trust=0.95, attachment=0.95, irritation=0.70, mood_valence=-0.3
    ),
}

_REACTION_DEFINITION = (
    "\n- reaction: phản ứng cảm xúc của Chisa (calm_warmth, flustered_affection, "
    "playful_pout, melancholic_care, cheerful_joy, guarded_cold, neutral)."
)
_REACTION_LIST = " | ".join(f'"{reaction}"' for reaction in REACTIONS)


def format_section(variant: Variant) -> str:
    """The `[OUTPUT FORMAT]` block: live for S0, production for S1, S1 plus reaction for S2."""
    if variant is Variant.S0:
        return CompanionContextBuilder.build_format_section()
    if variant is Variant.L1:
        return LABELLER_SYSTEM
    if variant is Variant.S1:
        return user_act_format_section()
    return user_act_format_section(
        extra_fields=[f'"reaction": {_REACTION_LIST}'], extra_definitions=_REACTION_DEFINITION
    )


def response_schema(variant: Variant) -> dict[str, Any]:
    """The reply schema with the sentiment object swapped for the variant's own."""
    schema = copy.deepcopy(CompanionContextBuilder.get_response_schema())
    if variant is Variant.S0:
        return schema
    if variant is Variant.L1:
        return user_act_sentiment_schema()
    reaction = {"reaction": {"type": "string", "enum": list(REACTIONS)}}
    extra = reaction if variant is Variant.S2 else None
    schema["properties"]["sentiment"] = user_act_sentiment_schema(extra)
    return schema


def sentiment_of(variant: Variant, parsed: dict[str, Any]) -> dict[str, Any] | None:
    """The labels in a parsed reply: nested under `sentiment`, or the whole object for L1."""
    if variant is Variant.L1:
        return parsed
    sentiment = parsed.get("sentiment")
    return sentiment if isinstance(sentiment, dict) else None


def to_stance(variant: Variant, sentiment: dict[str, Any]) -> str | None:
    """The user stance a sentiment implies, so every variant is comparable with S0."""
    if variant is Variant.S0:
        return sentiment.get("user_stance")
    return ACT_TO_STANCE.get(sentiment.get("user_act", ""))
