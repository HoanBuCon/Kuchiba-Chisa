"""Inline `[n]` markers the model writes; the server owns the final numbers (GRD-006)."""

from __future__ import annotations

import re
from collections.abc import Collection, Mapping

_MARKER = re.compile(r"([ \t]?)\[(\d{1,3})\]")
_FINAL_PUNCTUATION = ".!?…"
# A marker typed after the full stop belongs to the sentence it closes, not to the next one.
_MARKER_AFTER_STOP = re.compile(rf"([{_FINAL_PUNCTUATION}]+)((?:[ \t]?\[\d{{1,3}}\])+)")


def markers_in(text: str) -> list[int]:
    """Every marker number in reading order, repeats included."""
    return [int(number) for _, number in _MARKER.findall(text)]


def settle_marker_position(text: str) -> str:
    """Moves a marker written after the sentence's final punctuation in front of it."""
    return _MARKER_AFTER_STOP.sub(lambda match: f"{match.group(2)}{match.group(1)}", text)


def strip_markers(text: str) -> str:
    return _MARKER.sub("", text)


def keep_known_markers(text: str, known: Collection[int]) -> str:
    """A marker that points at no source is dropped, so the text never cites what does not exist."""
    return _MARKER.sub(lambda m: m.group(0) if int(m.group(2)) in known else "", text)


def number_by_first_appearance(text: str) -> dict[int, int]:
    """Contiguous numbers from 1 by first appearance; a repeated source keeps its number."""
    return {old: new for new, old in enumerate(dict.fromkeys(markers_in(text)), start=1)}


def renumber(text: str, numbers: Mapping[int, int]) -> str:
    return _MARKER.sub(lambda m: f"{m.group(1)}[{numbers[int(m.group(2))]}]", text)
