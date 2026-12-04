"""Rebuild the Qdrant `memories` index from the text Postgres holds (MEM-011)."""

from __future__ import annotations

from app.domain.entities.memory import MemoryPayload
from app.domain.interfaces.embedding_provider import IEmbeddingProvider
from app.domain.interfaces.memory_text_store import IMemoryTextStore, StoredMemory
from app.domain.interfaces.vector_store import IVectorStore

COLLECTION = "memories"
BATCH_SIZE = 32
PASSAGE_PREFIX = "passage: "


class RebuildMemoryIndexUseCase:
    def __init__(
        self,
        text_store: IMemoryTextStore,
        embedder: IEmbeddingProvider,
        vector_store: IVectorStore,
    ) -> None:
        self._text_store = text_store
        self._embedder = embedder
        self._vector_store = vector_store

    async def execute(self, owner: str | None = None) -> int:
        """Re-embed and upsert every memory of one owner, or of all owners; returns the count."""
        memories = await self._text_store.list_memories(owner)
        for start in range(0, len(memories), BATCH_SIZE):
            batch = memories[start : start + BATCH_SIZE]
            vectors = await self._embedder.embed_batch(
                [memory.content for memory in batch], prefix=PASSAGE_PREFIX
            )
            for memory, vector in zip(batch, vectors, strict=True):
                await self._vector_store.upsert_memory(
                    collection=COLLECTION,
                    point_id=memory.memory_id,
                    vector=vector,
                    payload=memory_payload(memory),
                )
        return len(memories)


def memory_payload(memory: StoredMemory) -> MemoryPayload:
    return MemoryPayload(
        user_id=memory.owner,
        conversation_id=memory.conversation_id,
        memory_type=memory.memory_type,
        importance_score=memory.importance_score,
        created_at=memory.created_at,
        expires_at=memory.expires_at,
        text_content=memory.content,
    )
