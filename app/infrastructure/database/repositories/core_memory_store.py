"""Core memory in Postgres, the source of truth for what Chisa remembers (MEM-011)."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert

from app.infrastructure.database.models.memory_metadata import MemoryMetadata
from app.infrastructure.database.models.thread import (
    CoreMemoryConsolidationModel,
    CoreMemoryModel,
    ThreadModel,
)
from app.infrastructure.database.repositories.ingestion_source import IngestionSourceRepository
from app.infrastructure.database.repositories.memory_fact_repository import (
    SqlAlchemyMemoryFactRepository,
)
from app.shared.utils.user_identity import normalize_user_id


class PostgresCoreMemoryStore:
    def __init__(self, session_factory: Callable[[], Any]) -> None:
        self._sessions = session_factory

    async def get(self, owner: str) -> dict[str, Any] | None:
        async with self._sessions() as session:
            return await session.scalar(
                select(CoreMemoryModel.content).where(CoreMemoryModel.owner_principal == owner)
            )

    async def put(self, owner: str, content: Mapping[str, Any]) -> None:
        statement = insert(CoreMemoryModel).values(
            owner_principal=owner, version=1, content=dict(content)
        )
        async with self._sessions() as session:
            await session.execute(
                statement.on_conflict_do_update(
                    index_elements=[CoreMemoryModel.owner_principal],
                    set_={
                        "content": statement.excluded.content,
                        "version": CoreMemoryModel.version + 1,
                    },
                )
            )
            await session.commit()

    async def delete(self, owner: str) -> bool:
        async with self._sessions() as session:
            result = await session.execute(
                delete(CoreMemoryModel).where(CoreMemoryModel.owner_principal == owner)
            )
            await session.commit()
            return bool(result.rowcount)


class SqlAlchemyPersonalDataPurge:
    def __init__(self, session: Any) -> None:
        self._session = session

    async def delete_core_memory(self, owner: str) -> None:
        await self._session.execute(
            delete(CoreMemoryModel).where(CoreMemoryModel.owner_principal == owner)
        )
        await self._session.execute(
            delete(CoreMemoryConsolidationModel).where(
                CoreMemoryConsolidationModel.owner_principal == owner
            )
        )

    async def delete_facts(self, owner: str) -> None:
        await SqlAlchemyMemoryFactRepository(self._session).delete_for_owner(owner)

    async def delete_memory_texts(self, owner: str) -> None:
        await self._session.execute(
            delete(MemoryMetadata).where(MemoryMetadata.user_id == normalize_user_id(owner))
        )

    async def forget_source_references(self, owner: str) -> None:
        await IngestionSourceRepository(self._session).forget_subject(owner)

    async def delete_threads(self, owner: str) -> list[UUID]:
        """Turns and their citations go with the thread, by the cascade."""
        deleted = await self._session.execute(
            delete(ThreadModel)
            .where(ThreadModel.owner_principal == owner)
            .returning(ThreadModel.id)
        )
        return list(deleted.scalars())
