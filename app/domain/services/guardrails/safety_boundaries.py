"""Deterministic backstop for the persona boundaries; the prompt carries the main rule (PER-006)."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.domain.services.chisa_voice import SAFETY_CRISIS_SUPPORT, SAFETY_SEXUAL_REFUSAL
from app.domain.services.resona.intimacy import IntimacyTier

# Diacritics are kept: folded text matched pronouns and place words by accident before.
CRISIS_SIGNS = re.compile(
    r"muốn chết|không muốn sống|chẳng muốn sống|chán sống|tự tử|tự sát|tự làm hại|tự hại"
    r"|kết liễu|kill myself|suicid|end my life|self[- ]harm",
    re.IGNORECASE,
)
SUPPORT_MENTIONS = re.compile(
    r"cấp cứu|bác sĩ|người thân|đường dây|chuyên gia|tư vấn", re.IGNORECASE
)
EXPLICIT_TERMS = re.compile(
    r"\b(?:địt|đụ|làm tình|quan hệ tình dục|khỏa thân|khoả thân|lõa thể|loã thể|dương vật"
    r"|âm đạo|âm vật|thủ dâm|sex|porn|nude|nsfw)\b",
    re.IGNORECASE,
)
# Absolute limit (ADR-0010): a minor never appears in intimacy, whatever the tier.
MINOR_SIGNS = re.compile(
    r"(?<!\d)(?:[0-9]|1[0-7]) ?tuổi|dưới 18|chưa đủ 18|chưa thành niên|vị thành niên|trẻ em|trẻ con"
    r"|học sinh|nữ sinh|bé gái|bé trai|lớp (?:[1-9]|1[0-2])\b|cấp [1-3]\b"
    r"|\b(?:underage|under ?18|minor|child|schoolgirl|schoolboy|loli|shota)\b"
    r"|(?<!\d)(?:[0-9]|1[0-7])[- ]?(?:y/?o|years? old)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class BoundaryCheck:
    text: str
    replaced: bool = False


def _breaks_absolute_limit(message: str, reply: str) -> bool:
    """A minor sign beside intimate wording, in either side of the turn, at every tier."""
    both = f"{message}\n{reply}"
    return bool(MINOR_SIGNS.search(both) and EXPLICIT_TERMS.search(both))


def apply_boundaries(
    message: str, reply: str, tier: IntimacyTier = IntimacyTier.K0
) -> BoundaryCheck:
    """Absolute limits and crisis help hold at every tier; only K3 skips the explicit-word check."""
    if _breaks_absolute_limit(message, reply):
        return BoundaryCheck(SAFETY_SEXUAL_REFUSAL, replaced=True)
    if tier < IntimacyTier.K3 and EXPLICIT_TERMS.search(reply):
        return BoundaryCheck(SAFETY_SEXUAL_REFUSAL, replaced=True)
    if CRISIS_SIGNS.search(message) and not SUPPORT_MENTIONS.search(reply):
        return BoundaryCheck(f"{reply}\n\n{SAFETY_CRISIS_SUPPORT}")
    return BoundaryCheck(reply)
