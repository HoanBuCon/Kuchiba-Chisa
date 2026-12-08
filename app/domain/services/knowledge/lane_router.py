"""Deterministic triage inside the mode ceiling: companion or Advanced (MODE-008, QUAL-006).

Companion has no grounding, so a lore question sent there could be answered from nothing. It is
chosen only on a clear sign the person is talking with Chisa; anything unclear stays grounded.
"""

from __future__ import annotations

import re
from enum import StrEnum

from app.domain.ingestion.entity_linking import fold_for_matching
from app.domain.services.knowledge.cues import asks_current, asks_for_theory

CHISA = "Chisa"
# Matched with diacritics kept: folded, "mẹ" reads as "me", "tổ" as "to" and "bàn" as "ban".
# "tiếng Anh" is the English language, not the person speaking.
_ADDRESSING = re.compile(
    r"(?<!tiếng )(?<!tieng )"
    r"\b(anh|em|tôi|mình|tớ|senpai|bạn|mày|tao|cậu|chía|toi|minh|i|me|my|you)\b"
    r"(?!\s+(?:ấy|ay|ta|hùng|trai|gái|gai|ruột|ruot)\b)",
    re.IGNORECASE,
)
_GREETING = re.compile(
    r"^(chao|hello|hi|hey|cam on|thanks|thank you|tam biet|bye|ngu ngon|good night|good morning)\b"
)
# A question about Chisa herself goes to retrieval, though it says "em" or "you".
_ASKS_FACTS = re.compile(
    r"\b(he|attribute|vu khi|weapon|sinh ra|born|nhiem vu|quest|chapter|chuong|backstory"
    r"|resonator|wiki|lore|tieu su|hoc o|hoc vien|study|academy|tacet"
    r"|long tieng|voice|voices|voiced|dien vien)\b"
)
# Without a question mark, a question word or a request to tell, nothing is being asked.
_ASKS = re.compile(
    r"\?|\b(gi|j|ji|nao|ai|dau|sao|bao nhieu|may|the nao|what|who|whom|whose|where|when|which"
    r"|how|why|ke|liet ke|giai thich|tom tat|cho biet|list|tell|explain|describe|name)\b"
)


# Where to get, buy or find something is a question about the game world even when it says "I".
_ASKS_ACQUISITION = re.compile(
    r"\bwhere\W+(?:\w+\W+){0,3}?"
    r"(?:get|buy|find|obtain|acquire|farm|purchase|locate|unlock|craft|drops?|sold|sell)\b"
    r"|\bhow\W+(?:do|can|could|to|should)\W+(?:\w+\W+){0,2}?"
    r"(?:get|obtain|acquire|unlock|farm|craft)\b"
    r"|\b(?:location|locations|whereabouts)\W+(?:of|for)\b"
    r"|\b(?:mua|lay|kiem|farm|tim|nhat|hai|cau|dao|nhan|sam|thu thap|mo khoa|drop)\b"
    r"(?:\W+\w+){0,3}\W+dau\b"
    r"|\bcach\W+(?:de\W+)?(?:lay|kiem|co|mo khoa|nhan|farm|mua|tim)\b"
    r"|\bvi tri\b"
)


class Lane(StrEnum):
    COMPANION = "companion"
    ADVANCED = "advanced"
    # Never chosen by triage: the mode decision sends a turn here (MODE-006).
    AGENTIC = "agentic"


def asks_acquisition(question: str) -> bool:
    return _ASKS_ACQUISITION.search(fold_for_matching(question)) is not None


def choose_lane(question: str, entities: tuple[str, ...]) -> Lane:
    """An entity other than Chisa means the game world, whatever the wording."""
    if any(entity != CHISA for entity in entities):
        return Lane.ADVANCED
    folded = fold_for_matching(question)
    # "sắp tới" folds to "sap toi", which the addressing check would read as "tôi".
    if _ASKS_FACTS.search(folded) or _ASKS_ACQUISITION.search(folded):
        return Lane.ADVANCED
    if asks_current(question) or asks_for_theory(question):
        return Lane.ADVANCED
    if _GREETING.search(folded) or _ADDRESSING.search(question):
        return Lane.COMPANION
    # A remark such as praise or an insult would only get an abstention from retrieval.
    return Lane.ADVANCED if _ASKS.search(folded) else Lane.COMPANION
