"""`search_lore`: a fixed path from question to reranked canon evidence (ADV-004, ADV-010)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Protocol

from app.domain.ingestion.entity_linking import EntityLinker
from app.domain.ingestion.text_normalization import normalize_text
from app.domain.interfaces.embedding_provider import (
    EmbeddingUnavailableError,
    IEmbeddingProvider,
)
from app.domain.interfaces.llm_provider import LLMCallBudget
from app.domain.interfaces.reranker import ICrossEncoderReranker, RerankerUnavailableError
from app.domain.models.evidence import (
    Evidence,
    EvidenceAccess,
    EvidenceProvenance,
    EvidenceScore,
)

QUERY_PREFIX = "query: "


class QueryTranslationError(RuntimeError):
    """The translator could not answer; retrieval continues with the original question."""


class IQueryTranslator(Protocol):
    async def to_english(self, question: str, budget: LLMCallBudget | None = None) -> str: ...


@dataclass(frozen=True)
class LoreHit:
    evidence_id: str
    page_id: int
    title: str
    text: str
    section_path: tuple[str, ...]
    corpus_version: str
    source_kind: str
    score: float
    offset: int = 0
    url: str = ""
    license: str = ""
    revid: int = 0


class ILoreIndex(Protocol):
    async def search(
        self,
        text: str,
        vector: Sequence[float],
        *,
        own_titles: Sequence[str],
        mentioned: Sequence[str],
        limit: int,
    ) -> list[LoreHit]: ...


@dataclass(frozen=True)
class LoreSearchSettings:
    candidates: int = 50
    rerank_candidates: int = 15
    # Golden dev kept its accuracy at six (0.93, 0.92 at eight); every passage is paid each turn.
    top_k: int = 6
    # Top score each reranker must reach; its scale is its own, so an unknown one is not judged.
    min_scores: Mapping[str, float] = field(default_factory=dict)


@dataclass(frozen=True)
class LoreSearchResult:
    evidence: tuple[Evidence, ...]
    query: str
    entities: tuple[str, ...]
    # Machine-readable reasons a step fell back, for metrics and ADV-009 degraded replies.
    degraded: tuple[str, ...] = field(default=())
    strong: bool = True
    vector: tuple[float, ...] = ()


def rerank_document(hit: LoreHit) -> str:
    return f"{hit.title}\n{' > '.join(hit.section_path)}\n{hit.text}"


def to_evidence(hit: LoreHit, score: float) -> Evidence:
    return Evidence(
        evidence_id=hit.evidence_id,
        kind="lore",
        text=hit.text,
        provenance=EvidenceProvenance(
            source_id=hit.url or str(hit.page_id),
            source_type=hit.source_kind,
            collection=f"lore_{hit.source_kind}",
            source_version=hit.corpus_version,
            source_revision=hit.revid or None,
            source_title=hit.title,
            page_id=hit.page_id,
            section_id=" > ".join(hit.section_path) or None,
            chunk_index=hit.offset,
        ),
        access=EvidenceAccess(scope="public"),
        score=EvidenceScore(final=score, components={"fusion": hit.score}),
    )


class LoreSearchService:
    def __init__(
        self,
        index: ILoreIndex,
        embedder: IEmbeddingProvider,
        translator: IQueryTranslator,
        linker: EntityLinker,
        rerankers: Sequence[ICrossEncoderReranker],
        settings: LoreSearchSettings | None = None,
    ) -> None:
        self._index = index
        self._embedder = embedder
        self._translator = translator
        self._linker = linker
        self._rerankers = tuple(rerankers)
        self._settings = settings or LoreSearchSettings()

    async def search(
        self,
        question: str,
        budget: LLMCallBudget | None = None,
        *,
        english: str | None = None,
        relaxed: bool = False,
    ) -> LoreSearchResult:
        original = normalize_text(question)
        degraded: list[str] = []
        # A ready query spares the translation call, which the budget has already spent elsewhere.
        query = normalize_text(english or "") or await self._english(original, degraded, budget)
        # Aliases are bilingual, so either wording may be the one that names the entity.
        entities = tuple(dict.fromkeys((*self._linker.link(query), *self._linker.link(original))))
        vector = await self._query_vector(query, degraded)
        # A relaxed search drops the entity channels, so a wrongly linked name cannot steer it.
        scoped = bool(entities) and not relaxed
        hits = await self._index.search(
            query,
            vector,
            own_titles=self._linker.own_pages(entities) if scoped else (),
            mentioned=entities if scoped else (),
            limit=self._settings.candidates,
        )
        ranked, strong = await self._reranked(query, hits, degraded)
        evidence = tuple(to_evidence(hit, score) for hit, score in ranked[: self._settings.top_k])
        return LoreSearchResult(
            evidence, query, entities, tuple(degraded), strong and bool(hits), tuple(vector)
        )

    async def _query_vector(self, query: str, degraded: list[str]) -> list[float]:
        """An empty vector makes the index search lexically only (REL-005)."""
        try:
            return await self._embedder.embed_text(query, prefix=QUERY_PREFIX)
        except EmbeddingUnavailableError:
            degraded.append("embedding_unavailable")
            return []

    async def _english(
        self, question: str, degraded: list[str], budget: LLMCallBudget | None
    ) -> str:
        try:
            return normalize_text(await self._translator.to_english(question, budget)) or question
        except QueryTranslationError:
            degraded.append("translation_failed")
            return question

    async def _reranked(
        self, query: str, hits: list[LoreHit], degraded: list[str]
    ) -> tuple[list[tuple[LoreHit, float]], bool]:
        head = hits[: self._settings.rerank_candidates]
        documents = [rerank_document(hit) for hit in head]
        for reranker in self._rerankers:
            try:
                scores = await reranker.rerank(query, documents) if head else []
            except RerankerUnavailableError as error:
                degraded.append(f"rerank_{reranker.provider_name}_{error.failure_kind.value}")
                continue
            order = sorted(range(len(head)), key=lambda index: -scores[index])
            tail = hits[len(head) :]
            ranked = [(head[i], scores[i]) for i in order] + [(hit, hit.score) for hit in tail]
            minimum = self._settings.min_scores.get(reranker.provider_name)
            strong = minimum is None or not scores or max(scores) >= minimum
            return ranked, strong
        # Fusion order stays meaningful, so losing every reranker lowers quality but not safety.
        degraded.append("rerank_skipped")
        return [(hit, hit.score) for hit in hits], True
