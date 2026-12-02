"""Port for the durable text of long-term memories; Qdrant is only their index (MEM-011)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class StoredMemory:
    memory_id: str
    owner: str
    conversation_id: str | None
    memory_type: str
    content: str
    importance_score: float
    created_at: int
    expires_at: int | None


class IMemoryTextStore(Protocol):
    async def save(self, memory: StoredMemory) -> None:
        """Idempotent by `memory_id`, the same id the Qdrant point carries."""
        ...

    async def delete(self, memory_ids: Sequence[str]) -> None: ...

    async def list_memories(self, owner: str | None = None) -> list[StoredMemory]:
        """Memories that have text, for one owner or for everyone."""
        ...

    async def list_page(self, owner: str, limit: int, offset: int) -> list[StoredMemory]:
        """One owner's memories, newest first."""
        ...

    async def update_content(
        self, owner: str, memory_id: str, content: str
    ) -> StoredMemory | None:
        """None when the id is missing or belongs to someone else."""
        ...

    async def delete_for_owner(self, owner: str, memory_id: str) -> bool:
        """False when the id is missing or belongs to someone else."""
        ...

    async def delete_all_for_owner(self, owner: str) -> None: ...
