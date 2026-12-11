"""Wait for memory extraction on its real completion signal: the outbox row (MEM-005)."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from typing import Protocol
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.config.settings import settings

SUCCEEDED = "succeeded"
DEAD_LETTER = "dead_letter"
TERMINAL_STATUSES = frozenset({SUCCEEDED, DEAD_LETTER})
SETTLE_TIMEOUT_SECONDS = 180.0
POLL_INTERVAL_SECONDS = 1.0
# The job row is written with the turn, so this only covers a slow commit before the stream ends.
APPEAR_GRACE_SECONDS = 3.0
# A finished job may enqueue a follow-up (consolidation), so the queue must stay empty twice.
QUIET_POLLS = 2


class SettleTimeoutError(RuntimeError):
    """The outbox did not settle in time; usually the worker is not running."""


@dataclass(frozen=True)
class JobSnapshot:
    by_key: dict[str, str] = field(default_factory=dict)
    # Every job of the person that has not reached a terminal status, whatever its type.
    open_jobs: int = 0


class JobProbe(Protocol):
    async def snapshot(self, principal_id: UUID, keys: Sequence[str]) -> JobSnapshot: ...


@dataclass(frozen=True)
class SettleOutcome:
    # Turns awaited, jobs found for them, and how those jobs ended.
    turns: int
    queued: int
    succeeded: int
    failed: tuple[str, ...] = ()


def extraction_key(thread_id: str, turn_id: str) -> str:
    """The idempotency key `memory_job` gives the extraction of one stored turn."""
    return f"thread-memory:{thread_id}:{turn_id}"


def _outcome(snapshot: JobSnapshot, keys: Sequence[str]) -> SettleOutcome:
    present = {key: snapshot.by_key[key] for key in keys if key in snapshot.by_key}
    failed = tuple(key for key, status in present.items() if status == DEAD_LETTER)
    succeeded = sum(status == SUCCEEDED for status in present.values())
    return SettleOutcome(turns=len(keys), queued=len(present), succeeded=succeeded, failed=failed)


def _is_quiet(snapshot: JobSnapshot, keys: Sequence[str], grace_over: bool) -> bool:
    present = [snapshot.by_key[key] for key in keys if key in snapshot.by_key]
    unfinished = any(status not in TERMINAL_STATUSES for status in present)
    waiting_for_row = len(present) < len(keys) and not grace_over
    return not unfinished and not waiting_for_row and snapshot.open_jobs == 0


async def wait_until_settled(  # noqa: PLR0913 - the clock and sleep are injected for tests
    probe: JobProbe,
    principal_id: UUID,
    keys: Sequence[str],
    *,
    deadline_seconds: float = SETTLE_TIMEOUT_SECONDS,
    interval: float = POLL_INTERVAL_SECONDS,
    grace: float = APPEAR_GRACE_SECONDS,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> SettleOutcome:
    """Returns once every expected job is terminal and the person's queue stayed empty."""
    started = clock()
    quiet = 0
    while True:
        snapshot = await probe.snapshot(principal_id, keys)
        quiet = quiet + 1 if _is_quiet(snapshot, keys, clock() - started >= grace) else 0
        if quiet >= QUIET_POLLS:
            return _outcome(snapshot, keys)
        if clock() - started >= deadline_seconds:
            raise SettleTimeoutError(
                f"{len(keys)} expected jobs, {snapshot.open_jobs} still open "
                f"after {deadline_seconds:.0f}s"
            )
        await sleep(interval)


_BY_KEY = text(
    "SELECT idempotency_key, status FROM durable_background_jobs "
    "WHERE principal_id = :principal AND idempotency_key = ANY(:keys)"
)
_OPEN = text(
    "SELECT count(*) FROM durable_background_jobs "
    "WHERE principal_id = :principal AND status NOT IN ('succeeded', 'dead_letter')"
)


class SqlJobProbe:
    """Reads `durable_background_jobs` with a read-only transaction; it never writes."""

    def __init__(self, engine: AsyncEngine | None = None) -> None:
        self._engine = engine or create_async_engine(settings.DATABASE_URL)

    async def snapshot(self, principal_id: UUID, keys: Sequence[str]) -> JobSnapshot:
        async with self._engine.connect() as connection:
            await connection.execute(text("SET TRANSACTION READ ONLY"))
            rows = await connection.execute(
                _BY_KEY, {"principal": principal_id, "keys": list(keys)}
            )
            by_key = {str(row[0]): str(row[1]) for row in rows}
            open_jobs = (await connection.execute(_OPEN, {"principal": principal_id})).scalar_one()
        return JobSnapshot(by_key=by_key, open_jobs=int(open_jobs))

    async def close(self) -> None:
        await self._engine.dispose()
