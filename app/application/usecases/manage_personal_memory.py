"""View, edit and delete one person's own memories and facts (MEM-008)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from uuid import UUID

from app.application.usecases.rebuild_memory_index import (
    COLLECTION,
    PASSAGE_PREFIX,
    memory_payload,
)
from app.domain.interfaces.embedding_provider import IEmbeddingProvider
from app.domain.interfaces.memory_facts import IMemoryFactRepository, MemoryFact
from app.domain.interfaces.memory_text_store import IMemoryTextStore, StoredMemory
from app.domain.interfaces.vector_store import IVectorStore


class ManagePersonalMemoryUseCase:
    def __init__(
        self,
        text_store: IMemoryTextStore,
        embedder: IEmbeddingProvider,
        vector_store: IVectorStore,
        fact_repo_factory: Callable[[Any], IMemoryFactRepository],
    ) -> None:
        self._text_store = text_store
        self._embedder = embedder
        self._vector_store = vector_store
        self._fact_repo_factory = fact_repo_factory

    async def list_items(self, owner: str, limit: int, offset: int) -> list[StoredMemory]:
        return await self._text_store.list_page(owner, limit, offset)

    async def edit_item(self, owner: str, memory_id: UUID, content: str) -> StoredMemory | None:
        """Postgres first, then the index; a failed re-index is repaired by a rebuild (MEM-011)."""
        memory = await self._text_store.update_content(owner, str(memory_id), content)
        if memory is None:
            return None
        vector = await self._embedder.embed_text(memory.content, prefix=PASSAGE_PREFIX)
        await self._vector_store.upsert_memory(
            collection=COLLECTION,
            point_id=memory.memory_id,
            vector=vector,
            payload=memory_payload(memory),
        )
        return memory

    async def delete_item(self, owner: str, memory_id: UUID) -> bool:
        if not await self._text_store.delete_for_owner(owner, str(memory_id)):
            return False
        await self._vector_store.delete_points(COLLECTION, [str(memory_id)])
        return True

    async def delete_all_items(self, session: Any, owner: str) -> None:
        """Memories and the facts drawn from them; chat history, emotion and core memory stay."""
        await self._text_store.delete_all_for_owner(owner)
        await self._vector_store.delete_by_user(COLLECTION, owner)
        await self._fact_repo_factory(session).delete_for_owner(owner)

    async def list_facts(
        self, session: Any, owner: str, include_history: bool
    ) -> list[MemoryFact]:
        return await self._fact_repo_factory(session).list_for_owner(owner, include_history)

    async def delete_fact(self, session: Any, owner: str, fact_id: UUID) -> bool:
        return await self._fact_repo_factory(session).delete_one(owner, fact_id)
