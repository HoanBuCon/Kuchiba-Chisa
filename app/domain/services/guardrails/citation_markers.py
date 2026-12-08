"""Server-numbered inline citation markers: the model never writes a number (GRD-001)."""

from __future__ import annotations

from collections.abc import Sequence

_FINAL_PUNCTUATION = ".!?…"


def number_by_first_citation(evidence_ids: Sequence[str]) -> dict[str, int]:
    """Contiguous numbers from 1 in order of first citation; a repeated source reuses its number."""
    return {evidence_id: n for n, evidence_id in enumerate(dict.fromkeys(evidence_ids), start=1)}


def with_marker(sentence: str, number: int) -> str:
    """Puts ` [n]` before the sentence's final punctuation, or at its end without any."""
    text = sentence.rstrip()
    split = len(text.rstrip(_FINAL_PUNCTUATION))
    return f"{text[:split]} [{number}]{text[split:]}"
