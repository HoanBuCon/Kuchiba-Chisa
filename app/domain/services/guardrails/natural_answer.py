"""Light anti-fabrication for a free-form lore answer: literal checks only (GRD-001, GRD-003)."""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable
from dataclasses import dataclass

from app.domain.services.guardrails.citation_markers import (
    keep_known_markers,
    number_by_first_appearance,
    renumber,
    settle_marker_position,
    strip_markers,
)
from app.domain.services.guardrails.literal_facts import introduces_numbers, invents_names

# A sentence ends at its final punctuation or at a line break, so lists keep their layout.
_BREAK = re.compile(r"((?<=[.!?…])[ \t]+|\n+)")
_LIST_PREFIX = re.compile(r"^\s*(?:[-*•]|\d{1,2}[.)])\s+")
_HAS_WORD = re.compile(r"\w")
# Chisa naming herself and addressing Senpai is voice, never a new fact.
VOICE_NAMES = "Chisa Senpai"


@dataclass(frozen=True)
class NaturalAnswer:
    """The kept text with server numbers, and the source numbers behind it in that order."""

    text: str
    cited: tuple[int, ...]


def guard_natural_answer(
    answer: str, *, known_sources: Collection[int], known_text: Iterable[str]
) -> NaturalAnswer | None:
    """None when no sentence survives; otherwise the answer renumbered by first appearance."""
    known = f"{VOICE_NAMES} {' '.join(known_text)}"
    marked = keep_known_markers(settle_marker_position(answer.strip()), known_sources)
    kept = _drop_invented_sentences(marked, known)
    if not _HAS_WORD.search(strip_markers(kept)):
        return None
    numbers = number_by_first_appearance(kept)
    return NaturalAnswer(renumber(kept.strip(), numbers), tuple(numbers))


def _drop_invented_sentences(text: str, known: str) -> str:
    parts = _BREAK.split(text)
    # Even positions are sentences, odd ones the break after them; a break leaves with its sentence.
    pieces = [
        (sentence, parts[i + 1] if i + 1 < len(parts) else "")
        for i, sentence in enumerate(parts)
        if i % 2 == 0
    ]
    return "".join(
        sentence + after for sentence, after in pieces if not _invents_facts(sentence, known)
    ).strip()


def _invents_facts(sentence: str, known: str) -> bool:
    """A number or proper name in none of the sources, the question or the conversation."""
    plain = _LIST_PREFIX.sub("", strip_markers(sentence))
    return introduces_numbers(plain, known) or invents_names(plain, known)
