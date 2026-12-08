"""Merging and de-duplicating evidence from several searches, shared by every retrieval round."""

from __future__ import annotations

from collections.abc import Sequence
from itertools import zip_longest

from app.domain.models.evidence import Evidence
from app.domain.services.knowledge.lore_search import LoreSearchResult


def unique_evidence(evidence: Sequence[Evidence]) -> tuple[Evidence, ...]:
    """Keeps one passage per id, in first-seen order."""
    return tuple({item.evidence_id: item for item in reversed(evidence)}.values())[::-1]


def merge_results(
    results: Sequence[LoreSearchResult], query: str, limit: int, *, required_from: int = 0
) -> LoreSearchResult:
    """Round-robin keeps each search's best passage in, so no entity is crowded out."""
    ranked = (item for group in zip_longest(*(r.evidence for r in results)) for item in group)
    evidence = unique_evidence([item for item in ranked if item is not None])
    return LoreSearchResult(
        evidence=evidence[:limit],
        query=query,
        entities=tuple(dict.fromkeys(e for r in results for e in r.entities)),
        degraded=tuple(dict.fromkeys(d for r in results for d in r.degraded)),
        # Each planned part needs its own evidence; searches before `required_from` add recall only.
        strong=all(r.strong for r in results[required_from:]),
        vector=results[0].vector,
    )
