"""Han-Viet readings of Chinese names, a bridge for Vietnamese questions (KNW-009)."""

from __future__ import annotations

from collections.abc import Mapping

from app.domain.ingestion.han_viet_data import HAN_VIET_READINGS

# Traditional first: Unihan reads traditional characters far more often than simplified ones.
CHINESE_LANGUAGES = ("Chinese (T)", "Chinese (S)")
NAME_SEPARATORS = frozenset(" ·・")
# A single syllable ("thien") is an ordinary Vietnamese word, so it would link by accident.
MIN_SYLLABLES = 2


def han_viet_reading(name: str, readings: Mapping[str, str] = HAN_VIET_READINGS) -> str | None:
    """Read a whole name or nothing: a gap in the map would turn the alias into a guess."""
    syllables = []
    for char in name:
        if char in NAME_SEPARATORS:
            continue
        syllable = readings.get(char)
        if syllable is None:
            return None
        syllables.append(syllable)
    if len(syllables) < MIN_SYLLABLES:
        return None
    return " ".join(syllables).title()
