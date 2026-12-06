"""What one person's last week left behind, read for the weekly reflection job (MEM-010)."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select

from app.domain.interfaces.core_memory_consolidation import EpisodicMemory, IEpisodicMemorySource
from app.domain.interfaces.memory_reflection import ReflectionInputs
from app.infrastructure.database.models.thread import ThreadModel, ThreadSummaryModel
from app.infrastructure.database.repositories.memory_fact_repository import (
    SqlAlchemyMemoryFactRepository,
)

MAX_MEMORIES = 30
# The store returns oldest first, so the whole window is read to keep its newest end.
MEMORY_FETCH_CAP = 1000
MAX_FACTS = 30
MAX_SUMMARIES = 5
# Keeps the prompt small however long a stored text is.
MAX_TEXT_CHARS = 400


class PostgresReflectionInputSource:
    def __init__(self, session_factory: Callable[[], Any], memories: IEpisodicMemorySource) -> None:
        self._sessions = session_factory
        self._memories = memories

    async def load(self, owner: str, since: int) -> ReflectionInputs:
        window = await self._memories.list_user_memories_since(owner, since, MEMORY_FETCH_CAP)
        episodic = newest_memories(window)
        since_at = datetime.fromtimestamp(since, UTC)
        async with self._sessions() as session:
            facts = await SqlAlchemyMemoryFactRepository(session).list_for_owner(owner)
            summaries = await session.scalars(
                select(ThreadSummaryModel.summary)
                .join(ThreadModel, ThreadModel.id == ThreadSummaryModel.thread_id)
                .where(
                    ThreadModel.owner_principal == owner,
                    ThreadSummaryModel.updated_at >= since_at,
                )
                .order_by(ThreadSummaryModel.updated_at.desc())
                .limit(MAX_SUMMARIES)
            )
            summary_texts = list(summaries)
        recent_facts = [
            f"{fact.subject} {fact.predicate} {fact.object}"
            for fact in facts
            if fact.valid_from >= since_at
        ]
        return ReflectionInputs(
            memories=[_clip(memory.text) for memory in episodic],
            facts=[_clip(text) for text in recent_facts[:MAX_FACTS]],
            thread_summaries=[_clip(text) for text in summary_texts],
        )


def newest_memories(oldest_first: Sequence[EpisodicMemory]) -> list[EpisodicMemory]:
    """The newest MAX_MEMORIES of a window, still in chronological order."""
    return list(oldest_first[-MAX_MEMORIES:])


def _clip(text: str) -> str:
    return text[:MAX_TEXT_CHARS]
