"""Gold stage: assemble every page's accepted silver into one chunked corpus (ING-004, ING-011)."""

from __future__ import annotations

import hashlib
import re
from collections import Counter, defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Any

from app.domain.ingestion.chunking import (
    SENTENCE_END,
    Chunk,
    Chunker,
    ChunkPolicy,
    TokenCounter,
)
from app.domain.ingestion.corpus_safety import CorpusSafetyPolicy
from app.domain.ingestion.dedup import OwnerPolicy, deduplicate, drop_duplicate_bodies, fingerprint
from app.domain.ingestion.documents import CanonicalDocument
from app.domain.ingestion.knowledge import (
    StructuredPage,
    build_knowledge,
    enrich_chunks,
    knowledge_counts,
)
from app.domain.ingestion.page_checks import SAFETY_REASON_PREFIX, Verdict
from app.domain.ingestion.pages import PageState
from app.domain.ingestion.stored_safety import unsafe_pages
from app.domain.ingestion.units import Unit, document_units
from app.domain.interfaces.gold import IGoldStore, IStructuredStore
from app.domain.interfaces.silver import ISilverLedger, ISilverStore
from app.domain.interfaces.wiki_ingestion import IWikiInventory

_SPACES = re.compile(r"\s+")


@dataclass(frozen=True)
class GoldSettings:
    assembler_version: str
    config_hash: str
    tokenizer_model: str
    chunk_policy: ChunkPolicy
    owner_policy: OwnerPolicy
    tiny_chunk_tokens: int
    tokenizer_sha256: str = ""


@dataclass(frozen=True)
class GoldReport:
    corpus_version: str
    path: str
    quality: dict[str, int]
    # Page -> rules broken by its stored text; nothing of such a page enters the corpus.
    withheld: dict[int, tuple[str, ...]] = field(default_factory=dict)


@dataclass(frozen=True)
class _Assembly:
    units: tuple[Unit, ...]
    kept_units: tuple[Unit, ...]
    duplicate_of: dict[str, int]
    chunked: list[Chunk]


@dataclass(frozen=True)
class _Screened:
    """The inputs that passed the stored-text scan and what was assembled from them."""

    documents: list[CanonicalDocument]
    states: dict[int, PageState]
    structured: dict[int, StructuredPage]
    assembly: _Assembly
    withheld: dict[int, tuple[str, ...]]


def corpus_fingerprint(chunks: Sequence[Chunk]) -> str:
    """Equal for two runs with the same content, whatever their dates, so a no-op is visible."""
    digest = hashlib.sha256()
    for evidence, text in sorted((chunk.evidence_id, chunk.text) for chunk in chunks):
        digest.update(f"{evidence}\0{text}\0".encode())
    return digest.hexdigest()


def _collapsed(text: str) -> str:
    return _SPACES.sub(" ", text).strip()


def uncovered_units(units: Sequence[Unit], chunks: Sequence[Chunk]) -> list[Unit]:
    """Coverage invariant (ING-004): every kept unit's text survives chunking unchanged."""
    by_page: dict[int, list[str]] = defaultdict(list)
    for chunk in chunks:
        by_page[chunk.page_id].append(chunk.text)
    corpus = {page: _collapsed(" ".join(texts)) for page, texts in by_page.items()}
    return [unit for unit in units if not _is_covered(unit.text, corpus.get(unit.page_id, ""))]


def _is_covered(text: str, corpus: str) -> bool:
    """Long turns are cut with overlap, so they may only appear whole sentence by sentence."""
    if _collapsed(text) in corpus:
        return True
    return all(_sentence_covered(_collapsed(s), corpus) for s in SENTENCE_END.split(text))


def _sentence_covered(sentence: str, corpus: str) -> bool:
    # A sentence over the model limit is the one case cut between words.
    return sentence in corpus or all(word in corpus for word in sentence.split(" "))


def quality_report(
    chunks: Sequence[Chunk], policy: ChunkPolicy, tiny_tokens: int
) -> dict[str, int]:
    """Numbers the data gate reads: size limits and exact duplicates (ING-004, ING-011)."""
    bodies = Counter(fingerprint(chunk.text) for chunk in chunks)
    return {
        "chunks": len(chunks),
        "max_tokens": max((chunk.tokens for chunk in chunks), default=0),
        "over_limit": sum(chunk.tokens > policy.max_tokens for chunk in chunks),
        "under_minimum": sum(chunk.tokens < policy.min_tokens for chunk in chunks),
        "tiny": sum(chunk.tokens < tiny_tokens for chunk in chunks),
        "duplicate_bodies": sum(count - 1 for count in bodies.values()),
    }


def with_attribution(
    chunks: Sequence[Chunk], documents: Sequence[CanonicalDocument]
) -> list[Chunk]:
    """Every point names its source page, revision and licence (ING-018)."""
    by_page = {document.page_id: document for document in documents}
    return [
        replace(
            chunk,
            url=by_page[chunk.page_id].url,
            license=by_page[chunk.page_id].license,
            revid=by_page[chunk.page_id].revid,
        )
        for chunk in chunks
    ]


class GoldStage:
    def __init__(
        self,
        inventory: IWikiInventory,
        silver: ISilverStore,
        ledger: ISilverLedger,
        gold: IGoldStore,
        count_tokens: TokenCounter,
        settings: GoldSettings,
        *,
        structured: IStructuredStore | None = None,
        safety: CorpusSafetyPolicy | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._inventory = inventory
        self._silver = silver
        self._ledger = ledger
        self._gold = gold
        self._chunker = Chunker(count_tokens, settings.chunk_policy)
        self._settings = settings
        self._structured = structured
        self._safety = safety or CorpusSafetyPolicy()
        self._clock = clock

    async def run(self) -> GoldReport:
        states = await self._inventory.load()
        documents, missing = await self._effective_documents(states)
        entries = await self._ledger.load()
        verdicts = [entries[pid] for pid, s in states.items() if s.in_text_scope and pid in entries]
        wiki_wide = self._structured.load() if self._structured else {}
        screened = self._screen(documents, states, wiki_wide)
        documents, wiki_wide = screened.documents, screened.structured
        assembly, withheld = screened.assembly, screened.withheld
        units, deduped_units, chunked = assembly.units, assembly.kept_units, assembly.chunked
        uncovered = uncovered_units(deduped_units, chunked)
        knowledge = build_knowledge(documents, screened.states, wiki_wide)
        chunks = with_attribution(
            enrich_chunks(drop_duplicate_bodies(chunked, self._settings.owner_policy), knowledge),
            documents,
        )
        quality = {
            **quality_report(chunks, self._settings.chunk_policy, self._settings.tiny_chunk_tokens),
            "pages": len(documents),
            "pages_without_silver": missing,
            "units_removed_as_duplicates": len(units) - len(deduped_units),
            "uncovered_units": len(uncovered),
            "pages_quarantined": sum(e.verdict is Verdict.QUARANTINE for e in verdicts),
            "pages_held": sum(e.verdict is Verdict.HOLD for e in verdicts),
            "pages_safety_blocked": len(
                withheld.keys()
                | {
                    e.page_id
                    for e in verdicts
                    if any(reason.startswith(SAFETY_REASON_PREFIX) for reason in e.reasons)
                }
            ),
        }
        version = self._gold.next_version(self._clock().date())
        manifest = self._manifest(version, documents, chunks, quality)
        manifest["safety"] = {
            "withheld_pages": {str(pid): list(rules) for pid, rules in sorted(withheld.items())}
        }
        manifest["counts"]["knowledge"] = knowledge_counts(knowledge)
        manifest["counts"]["entity_types"] = dict(
            Counter(e.entity_type for e in knowledge.entities)
        )
        manifest["counts"]["structured_pages"] = {
            "checked": len(wiki_wide),
            "with_infobox": sum(bool(page.infoboxes) for page in wiki_wide.values()),
        }
        path = self._gold.write(version, chunks, assembly.duplicate_of, knowledge, manifest)
        return GoldReport(version, path, quality, withheld)

    def _screen(
        self,
        documents: Sequence[CanonicalDocument],
        states: Mapping[int, PageState],
        wiki_wide: Mapping[int, StructuredPage],
    ) -> _Screened:
        """Reassemble without unsafe pages until none is left, so shared text finds a new owner."""
        withheld: dict[int, tuple[str, ...]] = {}
        while True:
            kept = [d for d in documents if d.page_id not in withheld]
            safe_states = {pid: s for pid, s in states.items() if pid not in withheld}
            outside = {pid: p for pid, p in wiki_wide.items() if pid not in withheld}
            assembly = self._assemble(kept)
            found = unsafe_pages(self._safety, kept, safe_states, outside, assembly.chunked)
            if not found:
                return _Screened(kept, safe_states, outside, assembly, withheld)
            withheld.update(found)

    def _assemble(self, documents: Sequence[CanonicalDocument]) -> _Assembly:
        units = tuple(unit for document in documents for unit in document_units(document))
        deduped = deduplicate(units, self._settings.owner_policy)
        chunked = self._chunker.chunk(deduped.units)
        return _Assembly(units, deduped.units, deduped.duplicate_of, chunked)

    async def _effective_documents(
        self, states: Mapping[int, PageState]
    ) -> tuple[list[CanonicalDocument], int]:
        """Use each page's last-known-good; a page that never passed its checks stays out."""
        entries = await self._ledger.load()
        documents, missing = [], 0
        for page_id in sorted(states):
            if not states[page_id].in_text_scope:
                continue
            entry = entries.get(page_id)
            if entry is None or entry.lkg_path is None:
                missing += 1
            else:
                documents.append(self._silver.load(entry.lkg_path))
        return documents, missing

    def _manifest(
        self,
        version: str,
        documents: Sequence[CanonicalDocument],
        chunks: Sequence[Chunk],
        quality: Mapping[str, int],
    ) -> dict[str, Any]:
        settings = self._settings
        return {
            "corpus_version": version,
            "created_at": self._clock().isoformat(),
            "components": {
                "assembler": settings.assembler_version,
                "safety_rules": self._safety.version,
                "config_hash": settings.config_hash,
                "cleaners": sorted({document.cleaner_version for document in documents}),
                "tokenizer": settings.tokenizer_model,
                "tokenizer_sha256": settings.tokenizer_sha256,
                "passage_prefix": settings.chunk_policy.passage_prefix,
            },
            "source_snapshot": {str(d.page_id): d.revid for d in documents},
            "counts": {
                "collection": dict(Counter(chunk.collection.value for chunk in chunks)),
                "family": dict(Counter(chunk.family or "" for chunk in chunks)),
                "kind": dict(Counter(chunk.kind for chunk in chunks)),
            },
            "logical_sha256": corpus_fingerprint(chunks),
            "quality": dict(quality),
        }
