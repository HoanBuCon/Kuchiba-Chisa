"""Periodic erasure of guest threads past the retention window (SEC-DATA-003, MEM-007).

Deleting a thread cascades to its turns and summary (CONV-004). The sweep is idempotent by
nature, so it runs on a plain timer like the role expiry sweep: the durable queue ties every job
to a member row, which a system task does not have.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

from sqlalchemy import String, cast, delete, exists, select
from sqlalchemy.exc import SQLAlchemyError

from app.infrastructure.database.models.account import AccountModel
from app.infrastructure.database.models.thread import ThreadModel
from app.infrastructure.database.models.user import User
from app.shared.utils.logger import get_logger

log = get_logger(__name__)

GUEST_CHANNEL = "web"


class GuestThreadPurger(Protocol):
    async def purge_batch(self, cutoff: datetime, limit: int) -> int:
        """Deletes up to `limit` expired rows created before `cutoff`; returns how many."""
        ...


class PostgresGuestThreadPurger:
    def __init__(self, session_factory: Callable[[], Any]) -> None:
        self._sessions = session_factory

    async def purge_batch(self, cutoff: datetime, limit: int) -> int:
        # Independent guards: the guest marker, the web channel, and no account or user row for
        # the owner. A thread that fails any one of them is a member's and is never touched.
        has_account = exists().where(cast(AccountModel.id, String) == ThreadModel.owner_principal)
        has_user = exists().where(cast(User.id, String) == ThreadModel.owner_principal)
        expired = (
            select(ThreadModel.id)
            .where(
                ThreadModel.is_guest.is_(True),
                ThreadModel.channel == GUEST_CHANNEL,
                ThreadModel.created_at < cutoff,
                ~has_account,
                ~has_user,
            )
            .order_by(ThreadModel.created_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        async with self._sessions() as session:
            result = await session.execute(delete(ThreadModel).where(ThreadModel.id.in_(expired)))
            await session.commit()
            return int(result.rowcount or 0)


class GuestRetentionSweeper:
    def __init__(
        self,
        purger: GuestThreadPurger,
        *,
        enabled: bool,
        retention_days: int,
        interval_seconds: float,
        batch_size: int,
        max_batches: int,
        label: str = "guest_threads",
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._purger = purger
        self._enabled = enabled
        self._retention = timedelta(days=retention_days)
        self._interval = interval_seconds
        self._batch_size = batch_size
        self._max_batches = max_batches
        self._label = label
        self._clock = clock

    async def sweep_once(self) -> int:
        """Returns rows deleted; after `max_batches` it stops and resumes next tick."""
        if not self._enabled:
            return 0
        cutoff = self._clock() - self._retention
        deleted = 0
        batches = 0
        while batches < self._max_batches:
            removed = await self._purger.purge_batch(cutoff, self._batch_size)
            batches += 1
            deleted += removed
            if removed < self._batch_size:
                break
        # Counts only: ids and content are personal data (MON-013).
        log.info(
            "Retention sweep finished", sweep=self._label, rows_deleted=deleted, batches=batches
        )
        return deleted

    async def run(self, stop: asyncio.Event) -> None:
        """Sweep until `stop` is set; a failed sweep is retried on the next tick."""
        while self._enabled and not stop.is_set():
            try:
                await self.sweep_once()
            except (SQLAlchemyError, OSError) as error:
                log.warning(
                    "Retention sweep failed", sweep=self._label, error_type=type(error).__name__
                )
            try:
                await asyncio.wait_for(stop.wait(), timeout=self._interval)
            except TimeoutError:
                continue
