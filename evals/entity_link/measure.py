"""A/B of the Han-Viet flag on identical questions: link hits, new wrong links, retrieval."""

from __future__ import annotations

import statistics
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Protocol

from app.domain.ingestion.entity_linking import EntityLinker
from app.domain.ingestion.knowledge import KnowledgeBase
from evals.dataset import GoldenCase, Split
from evals.entity_link.build import derive_readings, han_viet_aliases
from evals.entity_link.dataset import EntityQuery, QueryKind
from evals.metrics import hit_at_k, reciprocal_rank, wilson_interval

HIT_K = 5
RANK_K = 10
GOLDEN_KIND = "golden"


@dataclass(frozen=True)
class Probe:
    """One question and the entities it may legitimately link to."""

    id: str
    kind: str
    text: str
    expected: frozenset[str]
    # Entities that must be linked for the question to count as a hit; empty for plain controls.
    required: frozenset[str] = frozenset()
    pages: tuple[int, ...] = ()


@dataclass(frozen=True)
class LinkedPair:
    probe: Probe
    off: tuple[str, ...]
    on: tuple[str, ...]

    @property
    def introduced(self) -> tuple[str, ...]:
        return tuple(entity for entity in self.on if entity not in self.off)

    @property
    def introduced_wrong(self) -> tuple[str, ...]:
        return tuple(entity for entity in self.introduced if entity not in self.probe.expected)

    def hit(self, linked: Sequence[str]) -> bool:
        return bool(self.probe.required) and self.probe.required <= set(linked)


def build_linkers(knowledge: KnowledgeBase) -> tuple[EntityLinker, EntityLinker]:
    """(off, on) over the same store; the derived readings stand in for a KNW-009 corpus build."""
    extra = han_viet_aliases(derive_readings(knowledge))
    return (
        EntityLinker.from_knowledge(knowledge, extra, use_han_viet=False),
        EntityLinker.from_knowledge(knowledge, extra, use_han_viet=True),
    )


def query_probes(queries: Iterable[EntityQuery]) -> list[Probe]:
    return [
        Probe(q.id, q.kind.value, q.query, frozenset({q.entity}), required=frozenset({q.entity}))
        for q in queries
    ]


def _root_of_page(knowledge: KnowledgeBase) -> dict[int, str]:
    return {entity.page_id: entity.title.split("/")[0] for entity in knowledge.entities}


def golden_probes(cases: Iterable[GoldenCase], knowledge: KnowledgeBase) -> list[Probe]:
    """Existing golden questions as controls: what they legitimately link to is their own pages."""
    roots = _root_of_page(knowledge)
    probes = []
    for case in cases:
        expected = frozenset(roots[p.pageid] for p in case.relevant_pages if p.pageid in roots)
        # Same cases as `evals.retrieval.in_gate`: only verified dev cases measure retrieval.
        measured = case.split is Split.DEV and case.verified
        pages = tuple(p.pageid for p in case.relevant_pages) if measured else ()
        probes.append(Probe(case.id, GOLDEN_KIND, case.turns[-1].message, expected, pages=pages))
    return probes


def link_pairs(probes: Iterable[Probe], off: EntityLinker, on: EntityLinker) -> list[LinkedPair]:
    return [LinkedPair(p, off.link(p.text), on.link(p.text)) for p in probes]


@dataclass(frozen=True)
class LinkGroup:
    n: int
    hit_off: float | None
    hit_on: float | None
    # Questions where the flag added a link to an entity the question is not about.
    new_wrong: int
    new_wrong_rate: float | None
    changed: int


def _group(pairs: Sequence[LinkedPair]) -> LinkGroup:
    n = len(pairs)
    scored = [p for p in pairs if p.probe.required]
    wrong = sum(bool(p.introduced_wrong) for p in pairs)
    return LinkGroup(
        n=n,
        hit_off=sum(p.hit(p.off) for p in scored) / len(scored) if scored else None,
        hit_on=sum(p.hit(p.on) for p in scored) / len(scored) if scored else None,
        new_wrong=wrong,
        new_wrong_rate=wrong / n if n else None,
        changed=sum(p.on != p.off for p in pairs),
    )


def summarize_links(pairs: Sequence[LinkedPair]) -> dict[str, LinkGroup]:
    kinds = sorted({p.probe.kind for p in pairs})
    return {kind: _group([p for p in pairs if p.probe.kind == kind]) for kind in kinds}


def new_wrong_examples(pairs: Sequence[LinkedPair], limit: int) -> list[dict[str, object]]:
    examples: list[dict[str, object]] = [
        {
            "id": p.probe.id,
            "kind": p.probe.kind,
            "text": p.probe.text,
            "introduced": p.introduced_wrong,
        }
        for p in pairs
        if p.introduced_wrong
    ]
    return examples[:limit]


class Retriever(Protocol):
    """Ranks wiki page ids for a question with the linker built for one flag state."""

    async def ranked_pages(self, text: str, *, han_viet: bool) -> list[int]: ...


@dataclass(frozen=True)
class RetrievalPair:
    probe: Probe
    relevant: frozenset[int]
    off: tuple[int, ...]
    on: tuple[int, ...]


def entity_pages(knowledge: KnowledgeBase) -> dict[str, frozenset[int]]:
    """An entity's main page and its subpages, the pages its own chunks live on."""
    pages: dict[str, set[int]] = {}
    for entity in knowledge.entities:
        pages.setdefault(entity.title.split("/")[0], set()).add(entity.page_id)
    return {root: frozenset(ids) for root, ids in pages.items()}


def with_relevant_pages(
    probes: Iterable[Probe], pages: Mapping[str, frozenset[int]]
) -> list[Probe]:
    result = []
    for probe in probes:
        if probe.kind == GOLDEN_KIND:
            result.append(probe)
            continue
        owned = sorted(set().union(*(pages.get(e, frozenset()) for e in probe.required)))
        result.append(
            Probe(probe.id, probe.kind, probe.text, probe.expected, probe.required, tuple(owned))
        )
    return result


async def retrieve_pairs(probes: Iterable[Probe], retriever: Retriever) -> list[RetrievalPair]:
    pairs = []
    for probe in probes:
        if not probe.pages:
            continue
        off = await retriever.ranked_pages(probe.text, han_viet=False)
        on = await retriever.ranked_pages(probe.text, han_viet=True)
        pairs.append(RetrievalPair(probe, frozenset(probe.pages), tuple(off), tuple(on)))
    return pairs


def recall_at_k(ranked: Sequence[int], relevant: frozenset[int], k: int) -> float:
    """Share of the entity's pages (at most k of them) found in the top k."""
    if not relevant:
        return 0.0
    return len(relevant & set(ranked[:k])) / min(k, len(relevant))


@dataclass(frozen=True)
class RetrievalGroup:
    n: int
    hit_off: float
    hit_on: float
    recall_off: float
    recall_on: float
    mrr_off: float
    mrr_on: float
    # Questions whose first relevant page ranks lower with the flag on.
    regressed: int
    hit_on_ci95: tuple[float, float] = field(default=(0.0, 0.0))


def _retrieval_group(pairs: Sequence[RetrievalPair]) -> RetrievalGroup:
    def mean(values: Iterable[float]) -> float:
        return statistics.mean(values)

    def rank(ranked: Sequence[int], pair: RetrievalPair) -> float:
        return reciprocal_rank(ranked, set(pair.relevant), RANK_K)

    hits_on = sum(hit_at_k(p.on, set(p.relevant), HIT_K) for p in pairs)
    return RetrievalGroup(
        n=len(pairs),
        hit_off=mean(hit_at_k(p.off, set(p.relevant), HIT_K) for p in pairs),
        hit_on=hits_on / len(pairs),
        recall_off=mean(recall_at_k(p.off, p.relevant, HIT_K) for p in pairs),
        recall_on=mean(recall_at_k(p.on, p.relevant, HIT_K) for p in pairs),
        mrr_off=mean(rank(p.off, p) for p in pairs),
        mrr_on=mean(rank(p.on, p) for p in pairs),
        regressed=sum(rank(p.on, p) < rank(p.off, p) for p in pairs),
        hit_on_ci95=wilson_interval(hits_on, len(pairs)),
    )


def summarize_retrieval(pairs: Sequence[RetrievalPair]) -> dict[str, RetrievalGroup]:
    kinds = sorted({p.probe.kind for p in pairs})
    return {kind: _retrieval_group([p for p in pairs if p.probe.kind == kind]) for kind in kinds}


VARIANT = QueryKind.VARIANT.value
CANONICAL = QueryKind.CANONICAL.value
