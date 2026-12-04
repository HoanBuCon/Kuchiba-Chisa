"""Facts with a time of validity: what is true now and what used to be (MEM-004)."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True)
class MemoryFact:
    fact_id: UUID
    owner: str
    subject: str
    predicate: str
    object: str
    valid_from: datetime
    source_message_id: UUID | None
    confidence: float
    created_at: datetime
    valid_to: datetime | None = None
    superseded_by: UUID | None = None

    @property
    def is_current(self) -> bool:
        return self.valid_to is None

    def closed(self, at: datetime, superseded_by: UUID) -> MemoryFact:
        return replace(self, valid_to=at, superseded_by=superseded_by)


class IMemoryFactRepository(Protocol):
    """Runs in the caller's transaction; the caller commits."""

    async def current(self, owner: str, subject: str, predicate: str) -> MemoryFact | None: ...

    async def add(self, fact: MemoryFact) -> None: ...

    async def close(self, fact_id: UUID, valid_to: datetime, superseded_by: UUID) -> None: ...

    async def list_for_owner(
        self, owner: str, include_history: bool = False
    ) -> list[MemoryFact]: ...

    async def delete_for_owner(self, owner: str) -> None:
        """Only user erasure deletes facts (MEM-008); supersession never does."""
        ...

    async def delete_one(self, owner: str, fact_id: UUID) -> bool:
        """Delete one fact, relinking the older fact that points at it; False if not the owner's."""
        ...

class IFactRecorder(Protocol):
    """Records one claim in its own transaction; recording the same claim twice changes nothing."""

    async def record(
        self,
        owner: str,
        subject: str,
        predicate: str,
        object_: str,
        source_message_id: UUID | None,
        confidence: float,
    ) -> None: ...
