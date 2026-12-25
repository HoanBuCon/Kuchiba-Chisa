"""Free retrieval for E9: the staged canon collection and local embeddings, no LLM, no paid call."""

from __future__ import annotations

from pathlib import Path

from qdrant_client import AsyncQdrantClient

from app.config.settings import settings
from app.domain.ingestion.entity_linking import EntityLinker
from app.domain.ingestion.knowledge import Alias, KnowledgeBase
from app.domain.ingestion.text_normalization import normalize_text
from app.infrastructure.embeddings.fastembed_adapter import FastEmbedAdapter
from evals.retrieval import EMBED_THREADS, LINKED, StagedCorpusSearch, ranked_pages

QDRANT_TIMEOUT_SECONDS = 60


class StagedRetriever:
    """Two searches over one collection that differ only in the linker's Han-Viet switch."""

    def __init__(self, knowledge: KnowledgeBase, version: str, extra: list[Alias]) -> None:
        self._client = AsyncQdrantClient(
            url=settings.QDRANT_URL, api_key=settings.QDRANT_API_KEY, timeout=QDRANT_TIMEOUT_SECONDS
        )
        self._embedder = FastEmbedAdapter(threads=EMBED_THREADS)
        self._search = {
            flag: StagedCorpusSearch(
                self._client,
                version,
                EntityLinker.from_knowledge(knowledge, extra, use_han_viet=flag),
            )
            for flag in (False, True)
        }
        self._vectors: dict[str, list[float]] = {}

    async def ranked_pages(self, text: str, *, han_viet: bool) -> list[int]:
        query = normalize_text(text)
        if query not in self._vectors:
            self._vectors[query] = list(await self._embedder.embed_text(query, prefix="query: "))
        points = await self._search[han_viet].search(LINKED, query, self._vectors[query])
        return ranked_pages(points)

    async def aclose(self) -> None:
        await self._client.close()


def ingestion_dir(path: Path | None) -> Path:
    return path or Path(settings.INGESTION_DATA_DIR)
