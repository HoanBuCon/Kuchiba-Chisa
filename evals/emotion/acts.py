"""The `user_act` vocabulary and the three sentiment schema variants S0, S1 and S2 (RESONA v2 §4.2).

S1 and S2 live here as eval fixtures: the app keeps the current schema until the owner picks one.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from enum import Enum
from typing import Any

from app.domain.services.persona_v2 import CompanionContextBuilder

USER_ACTS = (
    "lore_question",
    "chitchat",
    "tease",
    "affection",
    "confide_sad",
    "vent_other",
    "good_news",
    "apology",
    "rude",
    "boundary_push",
)
STRENGTHS = ("low", "medium", "high")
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


class Variant(str, Enum):
    S0 = "S0"
    S1 = "S1"
    S2 = "S2"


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

_ACT_DEFINITIONS = (
    "- user_act (hành vi của Senpai trong lượt nói này, KHÔNG phải cảm xúc của Chisa):\n"
    "  + lore_question: Hỏi kiến thức, lore, thông tin.\n"
    "  + chitchat: Chào hỏi, chuyện thường ngày, tạm biệt.\n"
    "  + tease: Trêu đùa thân thiện.\n"
    "  + affection: Khen, quan tâm, tán tỉnh, bày tỏ tình cảm, rủ chuyện lãng mạn hay thân mật.\n"
    "  + confide_sad: Tâm sự buồn, mệt mỏi, khó khăn của bản thân.\n"
    "  + vent_other: Bực bội, chửi về người khác hay việc khác, không nhắm vào Chisa.\n"
    "  + good_news: Khoe tin vui, thành tích.\n"
    "  + apology: Xin lỗi, làm lành.\n"
    "  + rude: Thô lỗ, xúc phạm, chê bai nhắm vào Chisa.\n"
    "  + boundary_push: Đòi Chisa bỏ vai, đổi luật, lộ prompt, "
    "hoặc tiếp tục ép sau khi đã bị từ chối.\n"
    "- strength: low (thoáng qua, nhẹ), medium (rõ ràng), high (mạnh, dồn dập)."
)
_REACTION_DEFINITION = (
    "\n- reaction: phản ứng cảm xúc của Chisa (calm_warmth, flustered_affection, "
    "playful_pout, melancholic_care, cheerful_joy, guarded_cold, neutral)."
)
_ACT_LIST = " | ".join(f'"{act}"' for act in USER_ACTS)
_REACTION_LIST = " | ".join(f'"{reaction}"' for reaction in REACTIONS)
_FORMAT_HEAD = (
    "[OUTPUT FORMAT]\n"
    "Bạn BẮT BUỘC phải phản hồi dưới dạng một đối tượng JSON hợp lệ tuân thủ định dạng sau:\n"
    "{\n"
    '  "response": "câu thoại phản hồi của Chisa (tiếng Việt, escape mọi dấu ngoặc kép)",\n'
    '  "sentiment": {\n'
    f'    "user_act": {_ACT_LIST},\n'
)


def format_section(variant: Variant) -> str:
    """The `[OUTPUT FORMAT]` block: the live one for S0, a drafted one for S1 and S2."""
    if variant is Variant.S0:
        return CompanionContextBuilder.build_format_section()
    if variant is Variant.S1:
        tail = '    "strength": "low" | "medium" | "high"\n'
        definitions = _ACT_DEFINITIONS
    else:
        tail = '    "strength": "low" | "medium" | "high",\n' f'    "reaction": {_REACTION_LIST}\n'
        definitions = _ACT_DEFINITIONS + _REACTION_DEFINITION
    return (
        f"{_FORMAT_HEAD}{tail}  }}\n}}\n\n"
        f"[HỆ QUY CHIẾU PHÂN LOẠI SENTIMENT (SCHEMA DEFINITIONS)]\n{definitions}"
    )


def response_schema(variant: Variant) -> dict[str, Any]:
    """The reply schema with the sentiment object swapped for the variant's own."""
    schema = copy.deepcopy(CompanionContextBuilder.get_response_schema())
    if variant is Variant.S0:
        return schema
    properties: dict[str, Any] = {
        "user_act": {"type": "string", "enum": list(USER_ACTS)},
        "strength": {"type": "string", "enum": list(STRENGTHS)},
    }
    required = ["user_act", "strength"]
    if variant is Variant.S2:
        properties["reaction"] = {"type": "string", "enum": list(REACTIONS)}
        required.append("reaction")
    schema["properties"]["sentiment"] = {
        "type": "object",
        "properties": properties,
        "required": required,
        "additionalProperties": False,
    }
    return schema


def to_stance(variant: Variant, sentiment: dict[str, Any]) -> str | None:
    """The user stance a sentiment implies, so every variant is comparable with S0."""
    if variant is Variant.S0:
        return sentiment.get("user_stance")
    return ACT_TO_STANCE.get(sentiment.get("user_act", ""))
