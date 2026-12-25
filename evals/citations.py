"""Structural checks of citations v2: server-numbered `[n]` and a tier per source (GRD-006)."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from evals.dataset import Tier

MARKER = re.compile(r"\[(\d+)\]")
_KNOWN_TIERS = frozenset(tier.value for tier in Tier)


@dataclass(frozen=True)
class CitationCheck:
    problems: tuple[str, ...]

    @property
    def ok(self) -> bool:
        return not self.problems


def _entries(citations: object) -> list[Mapping[str, object]]:
    if not isinstance(citations, Sequence) or isinstance(citations, str):
        return []
    return [item for item in citations if isinstance(item, Mapping)]


def has_v2_fields(citations: object) -> bool:
    """Stored history and flag-off turns carry neither field, so they are not scored."""
    return any("index" in item or "tier" in item for item in _entries(citations))


def markers_in(answer: str) -> list[int]:
    """Every `[n]` in reading order, repeats included."""
    return [int(number) for number in MARKER.findall(answer)]


def cited_tiers(citations: object) -> tuple[str, ...]:
    return tuple(str(item["tier"]) for item in _entries(citations) if item.get("tier"))


def check_citations(answer: str, citations: object) -> CitationCheck | None:
    """None without v2 fields; otherwise every violation found, not just the first."""
    if not has_v2_fields(citations):
        return None
    entries = _entries(citations)
    tier_by_index = _tiers_by_index(entries)
    problems = [
        *_tier_problems(entries),
        *_index_problems(entries),
        *_marker_problems(markers_in(answer), tier_by_index),
    ]
    return CitationCheck(tuple(problems))


def _tiers_by_index(entries: Sequence[Mapping[str, object]]) -> dict[int, str]:
    tiers: dict[int, str] = {}
    for item in entries:
        index = item.get("index")
        if isinstance(index, int):
            tiers[index] = str(item.get("tier", ""))
    return tiers


def _tier_problems(entries: Sequence[Mapping[str, object]]) -> list[str]:
    tiers = [item.get("tier") for item in entries]
    problems = []
    if any(not tier for tier in tiers):
        problems.append("tier_missing")
    if any(tier and tier not in _KNOWN_TIERS for tier in tiers):
        problems.append("tier_unknown")
    return problems


def _index_problems(entries: Sequence[Mapping[str, object]]) -> list[str]:
    indexes = [item.get("index") for item in entries]
    if any(not isinstance(index, int) or index < 1 for index in indexes):
        return ["index_invalid"]
    return ["index_duplicate"] if len(set(indexes)) != len(indexes) else []


def _marker_problems(markers: Sequence[int], tier_by_index: Mapping[int, str]) -> list[str]:
    problems = []
    if any(number not in tier_by_index for number in markers):
        problems.append("marker_unknown")
    # Corpus and web sources share one numbering, assigned by first appearance in the answer.
    first_seen = list(dict.fromkeys(markers))
    if first_seen != list(range(1, len(first_seen) + 1)):
        problems.append("marker_not_contiguous")
    return problems
