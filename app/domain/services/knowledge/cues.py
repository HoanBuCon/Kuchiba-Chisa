"""Wording cues for lane, question type and web query, on folded text (ADV-002, ADV-003)."""

from __future__ import annotations

import re

from app.domain.ingestion.entity_linking import fold_for_matching

# Matched on folded text, so "giả thuyết" and "gia thuyet" are one cue.
_THEORY_CUES = re.compile(
    r"\b(gia thuyet|theory|theories|theorize|theorise|theorizing|fan theory|headcanon|head canon"
    r"|speculat\w*|lore an|hidden lore|giai ma|decode|decoding|suy doan|don doan|tin don|rumou?rs?"
    r"|(?:cong dong|nguoi choi|fan|fans|players?|community)(?:\s+\w+){0,2}\s+"
    r"(?:nghi|noi|giai thich|think|thinks|say|says|theory|believe|believes|guess|guesses)"
    r"|(?:cong dong|nguoi choi)(?:\s+\w+){0,2}\s+(?:doan|cho rang|tin|ban luan|thao luan))\b"
)
# "đoán" folds to "doan", which also reads "đoạn" (a passage), so the bare word needs no accents.
_ACCENTLESS_GUESS = re.compile(
    r"\b(?:dang|hay|thuong|ai|moi nguoi|nguoi ta) doan\b|\bdoan (?:gi|ve|xem|ra|the nao|sao|nhu)\b"
)
_ACCENTED_GUESS = re.compile(r"\b(?:đoán|đồn)\b")
# A current-events question needs a time cue and a topic cue, or one cue that is news by itself.
_CURRENT_TIME = re.compile(
    r"\b(hien tai|hien nay|hien gio|bay gio|luc nay|sap toi|sap ra|sap den|moi nhat|moi ra"
    r"|tuan nay|thang nay|dang dien ra|dang chay|dang hot|current|currently|upcoming|latest"
    r"|newest|next|this week|this month|right now|now|ongoing|coming|announced|when does"
    r"|khi nao|bao gio|ket thuc)\b"
)
_CURRENT_TOPIC = re.compile(
    r"\b(su kien|event|events|banner|gacha|convene|rerun|rate up|patch|update|phien ban|version"
    r"|ban cap nhat|cap nhat|thong bao|announcement|livestream|maintenance|bao tri|meta"
    r"|tier list|redeem code|gift code|giftcode)\b"
)
_CURRENT_ALONE = re.compile(
    r"\b(patch notes?|livestream|special program|redeem codes?|gift codes?|giftcode"
    r"|bao tri|maintenance|tier list)\b"
)
# Chat slang for the game; search engines know only the full name.
_GAME_ALIASES = re.compile(r"\b(wuwa|ww)\b", re.IGNORECASE)
GAME_NAME = "Wuthering Waves"
THEORY_SEARCH_WORD = "theories"
_THEORY_QUERY_WORDS = ("theor", "speculat", "headcanon", "decod", "interpret", "discussion")


def _has_accents(message: str) -> bool:
    return fold_for_matching(message) != message.casefold()


def asks_for_theory(message: str) -> bool:
    folded = fold_for_matching(message)
    if _THEORY_CUES.search(folded):
        return True
    # With accents the word is "đoán" or the passage "đoạn", so the spelling decides.
    if _has_accents(message):
        return _ACCENTED_GUESS.search(message.casefold()) is not None
    return _ACCENTLESS_GUESS.search(folded) is not None


def asks_current(message: str) -> bool:
    folded = fold_for_matching(message)
    if _CURRENT_ALONE.search(folded):
        return True
    return bool(_CURRENT_TIME.search(folded) and _CURRENT_TOPIC.search(folded))


def search_ready(query: str) -> str:
    """Expands chat slang so the search provider reads the game's real name."""
    if not _GAME_ALIASES.search(query):
        return query
    expanded = _GAME_ALIASES.sub(GAME_NAME, query)
    return expanded.replace(f"{GAME_NAME} {GAME_NAME}", GAME_NAME)


def theory_web_query(query: str) -> str:
    """A theory search names the wanted kind, or the provider ranks wiki pages over forum posts."""
    ready = search_ready(query)
    if any(word in ready.casefold() for word in _THEORY_QUERY_WORDS):
        return ready
    return f"{ready} {THEORY_SEARCH_WORD}"
