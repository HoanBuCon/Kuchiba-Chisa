"""Safety scan of exactly what a corpus stores: chunks and knowledge strings (SEC-RAG-001)."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence

from app.domain.ingestion.chunking import Chunk
from app.domain.ingestion.corpus_safety import (
    CorpusSafetyPolicy,
    document_name_texts,
    document_source_texts,
    infobox_texts,
    state_name_texts,
)
from app.domain.ingestion.documents import CanonicalDocument
from app.domain.ingestion.knowledge import QUEST_FAMILIES, StructuredPage, build_quest
from app.domain.ingestion.pages import PageState, PageStatus


def _quest_texts(document: CanonicalDocument) -> tuple[str, ...]:
    """Quest records join blocks in their own way, apart from the chunker."""
    if document.family not in QUEST_FAMILIES:
        return ()
    quest = build_quest(document)
    parts = (quest.description, quest.summary, "\n".join(quest.steps), "\n".join(quest.narration))
    return tuple(part for part in parts if part)


def unsafe_pages(
    policy: CorpusSafetyPolicy,
    documents: Sequence[CanonicalDocument],
    states: Mapping[int, PageState],
    structured: Mapping[int, StructuredPage],
    chunks: Sequence[Chunk],
) -> dict[int, tuple[str, ...]]:
    """Page ID -> broken rules, over everything that would be stored or embedded for it."""
    stored: dict[int, list[str]] = defaultdict(list)
    sources: dict[int, list[str]] = defaultdict(list)
    # The embedded form carries the title and section, and contains the stored text.
    for chunk in chunks:
        stored[chunk.page_id].append(chunk.embedding_text)
    for document in documents:
        stored[document.page_id].extend((*document_name_texts(document), *_quest_texts(document)))
        sources[document.page_id].extend(document_source_texts(document))
    for page_id, state in states.items():
        if state.status is not PageStatus.DELETED:
            stored[page_id].extend(state_name_texts(state))
    for page_id, page in structured.items():
        stored[page_id].extend((*page.redirects, *infobox_texts(page.infoboxes)))
        sources[page_id].extend(infobox_texts(page.infoboxes))
    found = {
        page_id: policy.stored_findings(page_id, sources.get(page_id, ()), texts)
        for page_id, texts in stored.items()
    }
    return {page_id: rules for page_id, rules in found.items() if rules}
