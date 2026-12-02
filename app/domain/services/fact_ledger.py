"""Decides when a new fact closes an older one (MEM-004)."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID

from app.domain.interfaces.memory_facts import IMemoryFactRepository, MemoryFact


def _key(text: str) -> str:
    return " ".join(text.casefold().split())


def _utcnow() -> datetime:
    return datetime.now(UTC)


class FactLedger:
    def __init__(
        self,
        repository: IMemoryFactRepository,
        clock: Callable[[], datetime] = _utcnow,
    ) -> None:
        self._repository = repository
        self._clock = clock

    async def record(
        self,
        owner: str,
        subject: str,
        predicate: str,
        object_: str,
        source_message_id: UUID | None = None,
        confidence: float = 1.0,
    ) -> MemoryFact:
        """Return the fact in force; a different object for the same claim supersedes the old."""
        # Claims are matched on the casefolded form, so that is also the stored one.
        subject, predicate, object_ = _key(subject), _key(predicate), object_.strip()
        current = await self._repository.current(owner, subject, predicate)
        if current is not None and _key(current.object) == _key(object_):
            return current

        now = self._clock()
        fact = MemoryFact(
            fact_id=uuid.uuid4(),
            owner=owner,
            subject=subject,
            predicate=predicate,
            object=object_,
            valid_from=now,
            source_message_id=source_message_id,
            confidence=confidence,
            created_at=now,
        )
        # Close first: one current fact per claim is a unique index; the pointer's FK is deferred.
        if current is not None:
            await self._repository.close(current.fact_id, now, fact.fact_id)
        await self._repository.add(fact)
        return fact
