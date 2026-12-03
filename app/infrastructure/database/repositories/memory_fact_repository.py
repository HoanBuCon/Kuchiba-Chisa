"""Postgres repository for facts with a time of validity (MEM-004)."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import delete, select, update

from app.domain.interfaces.memory_facts import MemoryFact
from app.infrastructure.database.models.memory_fact import MemoryFactModel
from app.shared.utils.user_identity import normalize_user_id_str


class SqlAlchemyMemoryFactRepository:
    """Owners are stored in canonical form, so the API, extraction and erasure keys all match."""

    def __init__(self, session: Any) -> None:
        self._session = session

    async def current(self, owner: str, subject: str, predicate: str) -> MemoryFact | None:
        row = await self._session.scalar(
            select(MemoryFactModel).where(
                MemoryFactModel.owner_principal == normalize_user_id_str(owner),
                MemoryFactModel.subject == subject,
                MemoryFactModel.predicate == predicate,
                MemoryFactModel.valid_to.is_(None),
            )
        )
        return _to_fact(row) if row else None

    async def add(self, fact: MemoryFact) -> None:
        self._session.add(
            MemoryFactModel(
                id=fact.fact_id,
                owner_principal=normalize_user_id_str(fact.owner),
                subject=fact.subject,
                predicate=fact.predicate,
                object=fact.object,
                valid_from=fact.valid_from,
                valid_to=fact.valid_to,
                superseded_by=fact.superseded_by,
                source_message_id=fact.source_message_id,
                confidence=fact.confidence,
                created_at=fact.created_at,
            )
        )
        await self._session.flush()

    async def close(self, fact_id: UUID, valid_to: datetime, superseded_by: UUID) -> None:
        await self._session.execute(
            update(MemoryFactModel)
            .where(MemoryFactModel.id == fact_id)
            .values(valid_to=valid_to, superseded_by=superseded_by)
        )

    async def list_for_owner(self, owner: str, include_history: bool = False) -> list[MemoryFact]:
        owner_key = normalize_user_id_str(owner)
        statement = select(MemoryFactModel).where(MemoryFactModel.owner_principal == owner_key)
        if not include_history:
            statement = statement.where(MemoryFactModel.valid_to.is_(None))
        rows = await self._session.scalars(statement.order_by(MemoryFactModel.valid_from))
        return [_to_fact(row) for row in rows]

    async def delete_for_owner(self, owner: str) -> None:
        await self._session.execute(
            delete(MemoryFactModel).where(
                MemoryFactModel.owner_principal == normalize_user_id_str(owner)
            )
        )

    async def delete_one(self, owner: str, fact_id: UUID) -> bool:
        row = await self._session.scalar(
            select(MemoryFactModel).where(
                MemoryFactModel.id == fact_id,
                MemoryFactModel.owner_principal == normalize_user_id_str(owner),
            )
        )
        if row is None:
            return False
        # The older fact keeps its closed validity and skips over the deleted link.
        await self._session.execute(
            update(MemoryFactModel)
            .where(MemoryFactModel.superseded_by == fact_id)
            .values(superseded_by=row.superseded_by)
        )
        await self._session.execute(delete(MemoryFactModel).where(MemoryFactModel.id == fact_id))
        return True


def _to_fact(row: MemoryFactModel) -> MemoryFact:
    return MemoryFact(
        fact_id=row.id,
        owner=row.owner_principal,
        subject=row.subject,
        predicate=row.predicate,
        object=row.object,
        valid_from=row.valid_from,
        valid_to=row.valid_to,
        superseded_by=row.superseded_by,
        source_message_id=row.source_message_id,
        confidence=row.confidence,
        created_at=row.created_at,
    )
