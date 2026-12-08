"""Deterministic Context Packer: per-section token budgets for the Composer (ADV-006, ADV-011)."""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import IntEnum, StrEnum
from typing import Protocol

from app.domain.interfaces.embedding_provider import IEmbeddingProvider
from app.domain.models.evidence import Evidence
from app.shared.utils.token_estimator import TokenEstimator

QUERY_PREFIX = "query: "
PASSAGE_PREFIX = "passage: "
_SENTENCE_BREAK = re.compile(r"(?<=[.!?…。])\s+|\n+")
_TRUNCATION_MARK = "…"


class PackSection(StrEnum):
    CANON = "canon"
    STRUCTURED = "structured"
    DIALOGUE = "dialogue"
    WEB = "web"
    HISTORY = "history"
    SUMMARY = "summary"
    MEMORIES = "memories"
    UNTRUSTED = "untrusted"


class TrustTier(IntEnum):
    """Lower is more trusted; memories are not a tier because they are never lore evidence."""

    CANON = 0
    STRUCTURED = 1
    DIALOGUE = 2


_TIER_SECTION = {
    TrustTier.CANON: PackSection.CANON,
    TrustTier.STRUCTURED: PackSection.STRUCTURED,
    TrustTier.DIALOGUE: PackSection.DIALOGUE,
}
_SOURCE_LABEL = re.compile(
    r"\A\[(?:" + "|".join(s.value for s in _TIER_SECTION.values()) + r"): [^\]\n]*\]\n"
)


def without_source_label(text: str) -> str:
    """Passage text as the source wrote it, without the label the packer adds for the Composer."""
    return _SOURCE_LABEL.sub("", text, count=1)


@dataclass(frozen=True)
class SectionBudgets:
    canon: int = 3000
    structured: int = 600
    dialogue: int = 500
    web: int = 900
    history: int = 1500
    summary: int = 300
    memories: int = 400
    untrusted: int = 400

    def of(self, section: PackSection) -> int:
        return int(getattr(self, section.value))


@dataclass(frozen=True)
class PackerSettings:
    budgets: SectionBudgets = field(default_factory=SectionBudgets)
    parent_expansion: bool = False
    max_parent_tokens: int = 900
    # One passage may take at most this share of its section, so a long one cannot starve the rest.
    item_share: float = 0.5
    # Relevance against diversity in MMR; 1.0 would be plain relevance order.
    mmr_lambda: float = 0.7
    # Below this a compressed passage is no longer worth its label.
    min_item_tokens: int = 40


class IParentTextSource(Protocol):
    async def texts(self, parent_ids: Sequence[str]) -> Mapping[str, str]: ...


@dataclass(frozen=True)
class PackInput:
    question: str
    evidence: Sequence[Evidence]
    history: Sequence[Mapping[str, str]] = ()
    memories: Sequence[str] = ()
    summary: str | None = None
    web: Sequence[str] = ()
    attachments: Sequence[str] = ()
    reference: str | None = None
    sub_queries: Sequence[str] = ()


@dataclass(frozen=True)
class PackedContext:
    evidence: tuple[Evidence, ...]
    history: tuple[dict[str, str], ...]
    memories: tuple[str, ...]
    summary: str | None
    web: tuple[str, ...]
    attachments: tuple[str, ...]
    reference: str | None
    tokens: Mapping[PackSection, int]
    degraded: tuple[str, ...] = ()


def truncate_to_tokens(text: str, limit: int, count: Callable[[str], int]) -> str:
    """The longest prefix within `limit` tokens, cut at a word boundary when one is near."""
    if limit <= 0:
        return ""
    if count(text) <= limit:
        return text
    low, high = 0, len(text)
    while low < high:
        middle = (low + high + 1) // 2
        if count(text[:middle] + _TRUNCATION_MARK) <= limit:
            low = middle
        else:
            high = middle - 1
    cut = text[:low]
    space = cut.rfind(" ")
    if space > low * 0.8:
        cut = cut[:space]
    return cut.rstrip() + _TRUNCATION_MARK if cut else ""


def cosine(left: Sequence[float], right: Sequence[float]) -> float:
    dot = sum(a * b for a, b in zip(left, right, strict=False))
    norm = math.sqrt(sum(a * a for a in left)) * math.sqrt(sum(b * b for b in right))
    return dot / norm if norm else 0.0


def edges_first(ranked: Sequence[Evidence]) -> tuple[Evidence, ...]:
    """Best first, second best last, weakest in the middle: models read the ends best."""
    front = ranked[0::2]
    back = ranked[1::2]
    return (*front, *reversed(back))


def tier_of(item: Evidence) -> TrustTier:
    """The one tier rule, shared by packing, live evidence events and citation cards."""
    provenance = item.provenance
    if provenance.collection.startswith("kb_"):
        return TrustTier.STRUCTURED
    if provenance.source_type == "dialogue" or provenance.collection == "lore_dialogue":
        return TrustTier.DIALOGUE
    return TrustTier.CANON


def _group_key(item: Evidence) -> str | None:
    provenance = item.provenance
    if provenance.parent_id:
        return f"parent:{provenance.parent_id}"
    if provenance.page_id is not None and provenance.section_id:
        return f"section:{provenance.page_id}:{provenance.section_id}"
    return None


def _split_sentences(text: str) -> list[str]:
    return [part.strip() for part in _SENTENCE_BREAK.split(text) if part.strip()]


class _QuerySimilarity:
    """Embeds the question and sub-queries once per pack; one failure disables embeddings."""

    def __init__(self, embedder: IEmbeddingProvider | None, queries: Sequence[str]) -> None:
        self._embedder = embedder
        self._queries = list(queries)
        self._vectors: list[list[float]] | None = None
        self.failed = False

    @property
    def available(self) -> bool:
        return self._embedder is not None and not self.failed

    async def query_vectors(self) -> list[list[float]]:
        if self._vectors is None:
            self._vectors = await self._embed(self._queries, QUERY_PREFIX)
        return self._vectors

    async def passage_vectors(self, texts: Sequence[str]) -> list[list[float]]:
        return await self._embed(texts, PASSAGE_PREFIX)

    async def _embed(self, texts: Sequence[str], prefix: str) -> list[list[float]]:
        if not self.available or self._embedder is None or not texts:
            return []
        try:
            return await self._embedder.embed_batch(list(texts), prefix=prefix)
        except Exception:  # noqa: BLE001  # any provider failure only costs relevance, never the turn
            self.failed = True
            return []


@dataclass
class _Candidate:
    item: Evidence
    text: str
    tier: TrustTier

    @property
    def label(self) -> str:
        provenance = self.item.provenance
        title = provenance.source_title or provenance.source_id
        return f"[{_TIER_SECTION[self.tier].value}: {title}]"


class ContextPacker:
    def __init__(
        self,
        settings: PackerSettings | None = None,
        *,
        embedder: IEmbeddingProvider | None = None,
        parents: IParentTextSource | None = None,
        count_tokens: Callable[[str], int] = TokenEstimator.estimate,
    ) -> None:
        self._settings = settings or PackerSettings()
        self._embedder = embedder
        self._parents = parents
        self._count = count_tokens

    async def pack(self, data: PackInput) -> PackedContext:
        similarity = _QuerySimilarity(self._embedder, (data.question, *data.sub_queries))
        degraded: list[str] = []
        candidates = await self._candidates(data.evidence, degraded)
        ranked: list[Evidence] = []
        tokens: dict[PackSection, int] = {}
        for tier in TrustTier:
            section = _TIER_SECTION[tier]
            group = [c for c in candidates if c.tier is tier]
            packed = await self._fit_group(group, section, similarity, len(data.sub_queries))
            ranked.extend(item for item, _ in packed)
            tokens[section] = sum(cost for _, cost in packed)
        if similarity.failed:
            degraded.append("packer_embedding_failed")
        history = self._fit_history(data.history)
        memories = self._fit_strings(data.memories, PackSection.MEMORIES, truncate_last=False)
        web = self._fit_strings(data.web, PackSection.WEB)
        untrusted = self._fit_strings(
            (*data.attachments, *([data.reference] if data.reference else [])),
            PackSection.UNTRUSTED,
        )
        summary = self._fit_summary(data.summary)
        tokens[PackSection.HISTORY] = sum(self._count(m["content"]) for m in history)
        tokens[PackSection.MEMORIES] = sum(self._count(text) for text in memories)
        tokens[PackSection.WEB] = sum(self._count(text) for text in web)
        tokens[PackSection.UNTRUSTED] = sum(self._count(text) for text in untrusted)
        tokens[PackSection.SUMMARY] = self._count(summary) if summary else 0
        attachments, reference = self._split_untrusted(untrusted, data)
        return PackedContext(
            evidence=edges_first(ranked),
            history=history,
            memories=memories,
            summary=summary,
            web=web,
            attachments=attachments,
            reference=reference,
            tokens=tokens,
            degraded=tuple(degraded),
        )

    async def _candidates(
        self, evidence: Sequence[Evidence], degraded: list[str]
    ) -> list[_Candidate]:
        # Memory, image and web records are never lore evidence; they travel in their own sections.
        lore = [item for item in evidence if item.kind == "lore"]
        merged = self._merge_same_parent(lore)
        expanded = await self._expand_parents(merged, degraded)
        return [_Candidate(item, item.text, tier_of(item)) for item in expanded]

    def _merge_same_parent(self, lore: Sequence[Evidence]) -> list[Evidence]:
        groups: dict[str, list[Evidence]] = {}
        order: list[str] = []
        for index, item in enumerate(lore):
            key = _group_key(item) or f"single:{index}"
            if key not in groups:
                order.append(key)
            groups.setdefault(key, []).append(item)
        return [self._merged(groups[key]) for key in order]

    @staticmethod
    def _merged(group: list[Evidence]) -> Evidence:
        best = max(group, key=lambda item: item.score.final)
        if len(group) == 1:
            return best
        by_position = sorted(group, key=lambda item: item.provenance.chunk_index or 0)
        text = "\n".join(dict.fromkeys(item.text for item in by_position))
        return best.model_copy(update={"text": text})

    async def _expand_parents(
        self, items: Sequence[Evidence], degraded: list[str]
    ) -> list[Evidence]:
        if not self._settings.parent_expansion or self._parents is None:
            return list(items)
        wanted = [i.provenance.parent_id for i in items if i.provenance.parent_id]
        if not wanted:
            return list(items)
        try:
            texts = await self._parents.texts(wanted)
        except Exception:  # noqa: BLE001  # a missing parent only means the chunk stays small
            degraded.append("parent_expansion_failed")
            return list(items)
        return [self._expanded(item, texts) for item in items]

    def _expanded(self, item: Evidence, texts: Mapping[str, str]) -> Evidence:
        parent_id = item.provenance.parent_id
        parent = texts.get(parent_id) if parent_id else None
        if not parent or item.text not in parent:
            return item
        bounded = truncate_to_tokens(parent, self._settings.max_parent_tokens, self._count)
        # Cutting the parent could drop the matched chunk itself, so the chunk stays when it would.
        return item.model_copy(update={"text": bounded}) if item.text in bounded else item

    async def _fit_group(
        self,
        group: list[_Candidate],
        section: PackSection,
        similarity: _QuerySimilarity,
        sub_query_count: int,
    ) -> list[tuple[Evidence, int]]:
        if not group:
            return []
        budget = self._settings.budgets.of(section)
        if sum(self._labelled_cost(c, c.text) for c in group) <= budget:
            ordered = sorted(group, key=lambda c: -c.item.score.final)
            return [self._whole(c) for c in ordered]
        ordered = await self._diverse_order(group, similarity, sub_query_count)
        return await self._fill(ordered, budget, similarity)

    def _labelled_cost(self, candidate: _Candidate, body: str) -> int:
        return self._count(f"{candidate.label}\n{body}")

    def _whole(self, candidate: _Candidate) -> tuple[Evidence, int]:
        text = f"{candidate.label}\n{candidate.text}"
        return candidate.item.model_copy(update={"text": text}), self._count(text)

    async def _diverse_order(
        self, group: list[_Candidate], similarity: _QuerySimilarity, sub_query_count: int
    ) -> list[_Candidate]:
        by_score = sorted(group, key=lambda c: -c.item.score.final)
        queries = await similarity.query_vectors()
        vectors = await similarity.passage_vectors([c.text for c in by_score])
        if not queries or len(vectors) != len(by_score):
            return by_score
        order = self._mmr(vectors, queries, sub_query_count)
        return [by_score[i] for i in order]

    def _mmr(
        self, vectors: list[list[float]], queries: list[list[float]], sub_query_count: int
    ) -> list[int]:
        remaining = list(range(len(vectors)))
        chosen: list[int] = []
        # Each sub-query claims its best passage first, so one topic cannot crowd out the others.
        for query in queries[1 : 1 + sub_query_count]:
            if remaining:
                best = max(remaining, key=lambda i: cosine(vectors[i], query))
                chosen.append(best)
                remaining.remove(best)
        relevance = [max(cosine(v, q) for q in queries) for v in vectors]
        lam = self._settings.mmr_lambda
        while remaining:
            best = max(remaining, key=lambda i: self._mmr_score(i, chosen, vectors, relevance, lam))
            chosen.append(best)
            remaining.remove(best)
        return chosen

    @staticmethod
    def _mmr_score(
        index: int,
        chosen: list[int],
        vectors: list[list[float]],
        relevance: list[float],
        lam: float,
    ) -> float:
        redundancy = max((cosine(vectors[index], vectors[j]) for j in chosen), default=0.0)
        return lam * relevance[index] - (1 - lam) * redundancy

    async def _fill(
        self, ordered: list[_Candidate], budget: int, similarity: _QuerySimilarity
    ) -> list[tuple[Evidence, int]]:
        cap = budget if len(ordered) == 1 else int(budget * self._settings.item_share)
        packed: list[tuple[Evidence, int]] = []
        used = 0
        for candidate in ordered:
            target = min(budget - used, cap)
            fitted = await self._fit_candidate(candidate, target, similarity)
            if fitted is None:
                # A smaller passage further down may still fit what is left.
                continue
            packed.append(fitted)
            used += fitted[1]
        return packed

    async def _fit_candidate(
        self, candidate: _Candidate, target: int, similarity: _QuerySimilarity
    ) -> tuple[Evidence, int] | None:
        if self._labelled_cost(candidate, candidate.text) <= target:
            return self._whole(candidate)
        body_limit = target - self._count(f"{candidate.label}\n")
        if body_limit < self._settings.min_item_tokens:
            return None
        body = await self._compress(candidate.text, body_limit, similarity)
        if not body:
            return None
        text = f"{candidate.label}\n{body}"
        cost = self._count(text)
        if cost > target:
            return None
        return candidate.item.model_copy(update={"text": text}), cost

    async def _compress(self, text: str, limit: int, similarity: _QuerySimilarity) -> str:
        """Keeps the sentences closest to the question, in their original order."""
        sentences = _split_sentences(text)
        queries = await similarity.query_vectors()
        vectors = await similarity.passage_vectors(sentences)
        if not queries or len(vectors) != len(sentences):
            return truncate_to_tokens(text, limit, self._count)
        scores = [max(cosine(v, q) for q in queries) for v in vectors]
        ranked = sorted(range(len(sentences)), key=lambda i: -scores[i])
        kept: set[int] = set()
        used = 0
        for index in ranked:
            cost = self._count(sentences[index]) + 1
            if used + cost <= limit:
                kept.add(index)
                used += cost
        if not kept:
            return truncate_to_tokens(sentences[ranked[0]], limit, self._count)
        separator = "\n" if "\n" in text else " "
        joined = separator.join(sentences[i] for i in sorted(kept))
        return truncate_to_tokens(joined, limit, self._count)

    def _fit_history(self, history: Sequence[Mapping[str, str]]) -> tuple[dict[str, str], ...]:
        budget = self._settings.budgets.of(PackSection.HISTORY)
        kept: list[dict[str, str]] = []
        used = 0
        for message in reversed(history):
            cost = self._count(message.get("content", ""))
            if used + cost > budget:
                break
            kept.append(dict(message))
            used += cost
        kept.reverse()
        # A reply without its question reads as noise, so the window starts on a user message.
        while kept and kept[0].get("role") != "user":
            kept.pop(0)
        return tuple(kept)

    def _fit_strings(
        self, texts: Sequence[str], section: PackSection, *, truncate_last: bool = True
    ) -> tuple[str, ...]:
        budget = self._settings.budgets.of(section)
        kept: list[str] = []
        used = 0
        for text in texts:
            cost = self._count(text)
            if used + cost <= budget:
                kept.append(text)
                used += cost
                continue
            remaining = budget - used
            if truncate_last and remaining >= self._settings.min_item_tokens:
                kept.append(truncate_to_tokens(text, remaining, self._count))
            if truncate_last:
                break
        return tuple(kept)

    def _fit_summary(self, summary: str | None) -> str | None:
        if not summary:
            return summary
        return truncate_to_tokens(summary, self._settings.budgets.summary, self._count) or None

    @staticmethod
    def _split_untrusted(
        untrusted: tuple[str, ...], data: PackInput
    ) -> tuple[tuple[str, ...], str | None]:
        """The fitted block keeps attachments first, the reply reference last."""
        if not data.reference:
            return untrusted, None
        reference_kept = len(untrusted) > len(data.attachments)
        if not reference_kept:
            return untrusted, None
        return untrusted[:-1], untrusted[-1]
