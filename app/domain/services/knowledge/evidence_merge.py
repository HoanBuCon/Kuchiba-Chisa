"""Merging and de-duplicating evidence from several searches, shared by every retrieval round."""

from __future__ import annotations

from collections.abc import Sequence
from itertools import zip_longest

from app.domain.models.evidence import Evidence
from app.domain.services.knowledge.lore_search import LoreSearchResult


def unique_evidence(evidence: Sequence[Evidence]) -> tuple[Evidence, ...]:
    """Keeps one passage per id, in first-seen order."""
    first: dict[str, Evidence] = {}
    for item in evidence:
        first.setdefault(item.evidence_id, item)
    return tuple(first.values())


def merge_results(
    results: Sequence[LoreSearchResult], query: str, limit: int, *, standalone_first: bool = False
) -> LoreSearchResult:
    ranked = _standalone_first(results, limit) if standalone_first else _round_robin(results)
    return LoreSearchResult(
        evidence=unique_evidence(ranked)[:limit],
        query=query,
        entities=tuple(dict.fromkeys(e for r in results for e in r.entities)),
        degraded=tuple(dict.fromkeys(d for r in results for d in r.degraded)),
        strong=_strong(results, standalone_first=standalone_first),
        vector=results[0].vector,
    )


def _round_robin(results: Sequence[LoreSearchResult]) -> list[Evidence]:
    """Each search's best passage comes first, so no entity is crowded out."""
    groups = zip_longest(*(r.evidence for r in results))
    return [item for group in groups for item in group if item is not None]


def _standalone_first(results: Sequence[LoreSearchResult], limit: int) -> list[Evidence]:
    """The standalone ranking keeps all but one slot per part; round-robin dropped its answers."""
    parts = results[1:]
    head = list(results[0].evidence[: max(1, limit - len(parts))])
    seen = {item.evidence_id for item in head}
    for part in parts:
        best = next((item for item in part.evidence if item.evidence_id not in seen), None)
        if best is not None:
            head.append(best)
            seen.add(best.evidence_id)
    return head + _round_robin(results)


def _strong(results: Sequence[LoreSearchResult], *, standalone_first: bool) -> bool:
    if not standalone_first:
        return all(r.strong for r in results)
    # Requiring every part abstained on chains the standalone search already answered.
    return results[0].strong or all(r.strong for r in results[1:])
