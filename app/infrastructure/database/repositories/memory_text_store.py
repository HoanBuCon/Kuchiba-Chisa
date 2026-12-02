"""Postgres home of memory text, so the Qdrant index can be rebuilt from it (MEM-011)."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert

from app.domain.interfaces.memory_text_store import StoredMemory
from app.infrastructure.database.models.memory_metadata import MemoryMetadata, MemoryType
from app.infrastructure.database.models.user import User
from app.shared.utils.user_identity import normalize_user_id

# The enum predates the extractor's labels; this keeps the two vocabularies reversible.
_TYPE_TO_ROW = {"user_fact": MemoryType.FACT, "shared_story": MemoryType.EPISODIC}
_ROW_TO_TYPE = {row_type: label for label, row_type in _TYPE_TO_ROW.items()}


class PostgresMemoryTextStore:
    def __init__(self, session_factory: Callable[[], Any]) -> None:
        self._sessions = session_factory

    async def save(self, memory: StoredMemory) -> None:
        owner = normalize_user_id(memory.owner)
        values = {
            "id": uuid.UUID(memory.memory_id),
            "user_id": owner,
            "conversation_id": memory.conversation_id,
            "memory_type": _TYPE_TO_ROW[memory.memory_type],
            "content": memory.content,
            "importance_score": memory.importance_score,
            "created_at": datetime.fromtimestamp(memory.created_at, UTC).replace(tzinfo=None),
            "expires_at": memory.expires_at,
        }
        async with self._sessions() as session:
            # Erasure deletes the users row and the foreign key cascades to the memories.
            await session.execute(
                insert(User)
                .values(id=owner, username=f"memory_{str(owner)[:6]}")
                .on_conflict_do_nothing(index_elements=[User.id])
            )
            await session.execute(insert(MemoryMetadata).values(**values).on_conflict_do_nothing())
            await session.commit()

    async def delete(self, memory_ids: Sequence[str]) -> None:
        if not memory_ids:
            return
        ids = [uuid.UUID(str(memory_id)) for memory_id in memory_ids]
        async with self._sessions() as session:
            await session.execute(delete(MemoryMetadata).where(MemoryMetadata.id.in_(ids)))
            await session.commit()

    async def list_memories(self, owner: str | None = None) -> list[StoredMemory]:
        statement = select(MemoryMetadata).where(MemoryMetadata.content.is_not(None))
        if owner is not None:
            statement = statement.where(MemoryMetadata.user_id == normalize_user_id(owner))
        async with self._sessions() as session:
            rows = (await session.scalars(statement.order_by(MemoryMetadata.created_at))).all()
        return [
            StoredMemory(
                memory_id=str(row.id),
                owner=str(row.user_id),
                conversation_id=row.conversation_id,
                memory_type=_ROW_TO_TYPE.get(row.memory_type, "user_fact"),
                content=row.content,
                importance_score=row.importance_score,
                created_at=int(row.created_at.replace(tzinfo=UTC).timestamp()),
                expires_at=row.expires_at,
            )
            for row in rows
        ]
