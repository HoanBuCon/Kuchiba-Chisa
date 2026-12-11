"""What a v2 turn knows about the person: emotion, core memory, recalled memories (S6)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.domain.entities.emotion import EmotionState


@dataclass(frozen=True)
class PersonalContext:
    emotion: EmotionState
    memories: tuple[str, ...] = ()
    degraded: tuple[str, ...] = field(default=())
    # The row as stored, before any read adjustment: what a label is applied to for the preview.
    stored_emotion: EmotionState | None = None


@dataclass(frozen=True)
class RecalledMemory:
    memory_id: str
    text: str
    score: float


class IMemoryRecall(Protocol):
    """Read-only search of one owner's long-term memory (MEM-003)."""

    async def recall(self, owner: str, query: str) -> tuple[RecalledMemory, ...]:
        """Empty when the owner has not consented to long-term memory (MEM-007)."""
        ...


class IPersonalContext(Protocol):
    async def load(self, owner: str, *, is_guest: bool, question: str) -> PersonalContext:
        """Guests get emotion only: they have no long-term memory (MEM-007)."""
        ...

    async def apply_sentiment(
        self, owner: str, sentiment: Mapping[str, Any], message: str | None = None
    ) -> None:
        """Update RESONA once for a stored turn (EMO-002, EMO-003)."""
        ...

    async def current_emotion(self, owner: str) -> EmotionState | None:
        """None when it cannot be read: the answer is already stored and must still arrive."""
        ...


class IPersonalDataPurge(Protocol):
    """Runs in the caller's transaction, so erasure succeeds or fails as one (MEM-008)."""

    async def delete_core_memory(self, owner: str) -> None: ...

    async def delete_facts(self, owner: str) -> None: ...

    async def delete_memory_texts(self, owner: str) -> None:
        """Postgres holds memory text (MEM-011), so withdrawal must reach it, not only Qdrant."""
        ...

    async def delete_threads(self, owner: str) -> None: ...


class ICoreMemoryStore(Protocol):
    async def get(self, owner: str) -> dict[str, Any] | None: ...

    async def put(self, owner: str, content: Mapping[str, Any]) -> None: ...

    async def delete(self, owner: str) -> bool: ...
