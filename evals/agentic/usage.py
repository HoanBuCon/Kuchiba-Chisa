"""What the server stored for a turn: the only source of its real cost (COST-001, COST-002).

`turn.completed` and `GET /threads/{id}/turns` carry no cost, so the harness reads the
`thread_turns` row the turn wrote. The lookup is read-only and returns numbers, never text.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Protocol
from uuid import UUID

from sqlalchemy import bindparam, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from evals.dataset import GoldenCase
from evals.targets import EvalTarget, Observation

_USAGE_SQL = text(
    "SELECT cost_usd, llm_calls, tool_calls "
    "FROM thread_turns WHERE thread_id = :thread_id AND turn_id IN :turn_ids"
).bindparams(bindparam("turn_ids", expanding=True))


@dataclass(frozen=True)
class TurnUsage:
    cost_usd: float
    llm_calls: int
    tool_calls: int


class StoredTurn(Protocol):
    cost_usd: float | None
    llm_calls: int
    tool_calls: int


def _unpriced(row: StoredTurn) -> bool:
    """A turn that called a model and cost nothing had no usage or price table, not a free call."""
    return row.cost_usd is None or (row.llm_calls > 0 and row.cost_usd <= 0)


def total_usage(rows: Sequence[StoredTurn], turns: int) -> TurnUsage | None:
    if len(rows) != turns or any(map(_unpriced, rows)):
        return None
    return TurnUsage(
        sum(float(row.cost_usd or 0.0) for row in rows),
        sum(row.llm_calls for row in rows),
        sum(row.tool_calls for row in rows),
    )


class UsageSource(Protocol):
    async def usage(self, thread_id: str, turn_ids: Sequence[str]) -> TurnUsage | None:
        """None when any of the turns is missing or was stored without a price."""
        ...


class PostgresUsageSource:
    """Reads `thread_turns` of the dev stack's database."""

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    @classmethod
    def connect(cls, database_url: str) -> PostgresUsageSource:
        return cls(create_async_engine(database_url, pool_size=1, max_overflow=0))

    async def ping(self) -> None:
        async with self._engine.connect() as connection:
            await connection.execute(text("SELECT 1"))

    async def usage(self, thread_id: str, turn_ids: Sequence[str]) -> TurnUsage | None:
        try:
            parameters = {
                "thread_id": UUID(thread_id),
                "turn_ids": [UUID(item) for item in turn_ids],
            }
            async with self._engine.connect() as connection:
                rows = (await connection.execute(_USAGE_SQL, parameters)).all()
        # A lost connection mid-run leaves one cost unknown instead of losing the paid report.
        except (SQLAlchemyError, OSError, ValueError):
            return None
        return total_usage(rows, len(turn_ids))

    async def close(self) -> None:
        await self._engine.dispose()


class MeteredTarget:
    """Adds the stored cost and call counts to what the inner target observed."""

    def __init__(self, inner: EvalTarget, source: UsageSource) -> None:
        self.name = inner.name
        self._inner = inner
        self._source = source

    async def answer(self, case: GoldenCase) -> Observation:
        observation = await self._inner.answer(case)
        thread_id, turn_ids = observation.raw.get("thread_id"), observation.raw.get("turn_ids")
        if not isinstance(thread_id, str) or not isinstance(turn_ids, list):
            return observation
        usage = await self._source.usage(thread_id, [str(item) for item in turn_ids])
        if usage is None:
            return observation
        return replace(
            observation,
            cost_usd=usage.cost_usd,
            llm_calls=usage.llm_calls,
            raw={**observation.raw, "tool_calls": usage.tool_calls},
        )
