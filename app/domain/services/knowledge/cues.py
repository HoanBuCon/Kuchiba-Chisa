"""Wording cues for lane, question type and web query, on folded text (ADV-002, ADV-003)."""

from __future__ import annotations

import re

from app.domain.ingestion.entity_linking import fold_for_matching

# Specific enough to decide alone; matched on folded text, so "giả thuyết" and "gia thuyet" agree.
_THEORY_SPECIFIC = re.compile(
    r"\b(gia thuyet|theory|theories|theorize|theorise|theorizing|fan theory|headcanon|head canon"
    r"|speculat\w*|lore an|hidden lore|giai ma|decode|decoding|tin don|rumou?rs?)\b"
)
# Chat uses these about anything ("Chisa đoán xem anh ăn gì"), so they need a lore anchor.
_THEORY_LOOSE = re.compile(
    r"\b(suy doan|don doan"
    r"|(?:cong dong|nguoi choi|fan|fans|players?|community)(?:\s+\w+){0,2}\s+"
    r"(?:nghi|noi|giai thich|think|thinks|say|says|believe|believes|guess|guesses)"
    r"|(?:cong dong|nguoi choi)(?:\s+\w+){0,2}\s+(?:doan|cho rang|tin|ban luan|thao luan))\b"
)
# "đoán" folds to "doan", which also reads "đoạn" (a passage), so the bare word needs no accents.
_ACCENTLESS_GUESS = re.compile(
    r"\b(?:dang|hay|thuong|ai|moi nguoi|nguoi ta) doan\b|\bdoan (?:gi|ve|xem|ra|the nao|sao|nhu)\b"
)
_ACCENTED_GUESS = re.compile(r"\b(?:đoán|đồn)\b")
_LORE_ANCHOR = re.compile(r"\b(lore|cot truyen|story|wuwa|ww|wuthering waves|game)\b")

# A news question needs a strong time word and a topic; "when does it end" is also asked of lore.
_CURRENT_TIME = re.compile(
    r"\b(hien tai|hien nay|hien gio|bay gio|luc nay|sap toi|sap ra|sap den|moi nhat|moi ra"
    r"|tuan nay|thang nay|dang dien ra|dang chay|dang hot|current|currently|upcoming|latest"
    r"|newest|phien ban moi|ban moi|this week|this month|right now|ongoing|announced)\b"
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

# Vietnamese verbs keep their marks: folded, "tim anh dau qua" (heart hurts) reads as a search.
_ACQUIRE_VERBS = "mua|lấy|kiếm|farm|tìm|nhặt|hái|câu|đào|nhận|sắm|thu thập|mở khóa|mở khoá|drop"
_ASKS_ACQUISITION_ACCENTED = re.compile(
    rf"\b(?:{_ACQUIRE_VERBS})\b(?:\W+\w+){{0,3}}\W+đâu\b"
    r"|\bcách\W+(?:để\W+)?(?:lấy|kiếm|mở khóa|mở khoá|nhận|farm|mua|tìm)\b"
    r"|\bvị trí\W+của\b"
)
# Without marks only the explicit "o dau" pair is safe.
_ASKS_ACQUISITION_PLAIN = re.compile(
    r"\b(?:mua|lay|kiem|farm|tim|nhat|hai|thu thap|mo khoa|drop)\b(?:\W+\w+){0,3}\W+o dau\b"
    r"|\bcach\W+(?:de\W+)?(?:lay|kiem|mo khoa|farm|mua)\b"
    r"|\bvi tri\W+cua\b"
)
# "How do I get Chisa to like me" is about a person, not a thing to acquire.
_NOT_A_THING = r"(?!\W+(?:chisa|her|him|me|you|them|us|senpai)\b)"
_ASKS_ACQUISITION_ENGLISH = re.compile(
    r"\bwhere\W+(?:\w+\W+){0,3}?"
    rf"(?:get|buy|find|obtain|acquire|farm|purchase|locate|unlock|craft|drops?|sold|sell)\b{_NOT_A_THING}"
    r"|\bhow\W+(?:do|can|could|to|should)\W+(?:\w+\W+){0,2}?"
    rf"(?:get|obtain|acquire|unlock|farm|craft)\b{_NOT_A_THING}"
    r"|\b(?:location|locations|whereabouts)\W+(?:of|for)\b"
)

# Chat slang for the game; search engines know only the full name.
_GAME_ALIASES = re.compile(r"\b(wuwa|ww)\b", re.IGNORECASE)
GAME_NAME = "Wuthering Waves"
THEORY_SEARCH_WORD = "theories"
_THEORY_QUERY_WORDS = ("theor", "speculat", "headcanon", "decod", "interpret", "discussion")


def _has_accents(message: str) -> bool:
    return fold_for_matching(message) != message.casefold()


def asks_for_theory(message: str, *, has_entity: bool = False) -> bool:
    """`has_entity`: the message names a game entity other than Chisa, which anchors loose cues."""
    folded = fold_for_matching(message)
    if _THEORY_SPECIFIC.search(folded):
        return True
    # With accents the word is "đoán" or the passage "đoạn", so the spelling decides.
    if _has_accents(message):
        loose = _THEORY_LOOSE.search(folded) or _ACCENTED_GUESS.search(message.casefold())
    else:
        loose = _THEORY_LOOSE.search(folded) or _ACCENTLESS_GUESS.search(folded)
    return bool(loose) and (has_entity or _LORE_ANCHOR.search(folded) is not None)


def asks_current(message: str) -> bool:
    folded = fold_for_matching(message)
    if _CURRENT_ALONE.search(folded):
        return True
    return bool(_CURRENT_TIME.search(folded) and _CURRENT_TOPIC.search(folded))


def asks_acquisition(message: str) -> bool:
    folded = fold_for_matching(message)
    return bool(
        _ASKS_ACQUISITION_ACCENTED.search(message.casefold())
        or _ASKS_ACQUISITION_PLAIN.search(folded)
        or _ASKS_ACQUISITION_ENGLISH.search(folded)
    )


def search_ready(query: str) -> str:
    """Expands chat slang so the search provider reads the game's real name."""
    if GAME_NAME.casefold() in query.casefold() or not _GAME_ALIASES.search(query):
        return query
    return _GAME_ALIASES.sub(GAME_NAME, query)


def theory_web_query(query: str) -> str:
    """A theory search names the wanted kind, or the provider ranks wiki pages over forum posts."""
    ready = search_ready(query)
    if any(word in ready.casefold() for word in _THEORY_QUERY_WORDS):
        return ready
    return f"{ready} {THEORY_SEARCH_WORD}"
