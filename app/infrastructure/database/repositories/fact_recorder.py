"""Records a claim in its own transaction for the background extractor (MEM-004, MEM-005)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from uuid import UUID

from app.domain.services.fact_ledger import FactLedger
from app.infrastructure.database.repositories.memory_fact_repository import (
    SqlAlchemyMemoryFactRepository,
)
from app.shared.utils.user_identity import normalize_user_id_str


class PostgresFactRecorder:
    def __init__(self, session_factory: Callable[[], Any]) -> None:
        self._sessions = session_factory

    async def record(
        self,
        owner: str,
        subject: str,
        predicate: str,
        object_: str,
        source_message_id: UUID | None,
        confidence: float,
    ) -> None:
        # Erasure deletes facts by the canonical id, so they are stored under it.
        async with self._sessions() as session:
            await FactLedger(SqlAlchemyMemoryFactRepository(session)).record(
                normalize_user_id_str(owner),
                subject,
                predicate,
                object_,
                source_message_id,
                confidence,
            )
            await session.commit()
