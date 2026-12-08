"""Reads the guild-clear rows of the durable job queue (IAM-009, REL-004)."""

from __future__ import annotations

import hashlib
import uuid

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.interfaces.guild_clear_jobs import GuildClearJobState, GuildClearJobView
from app.domain.models.background_job import BackgroundJobStatus, BackgroundJobType
from app.infrastructure.database.models.background_job import DurableBackgroundJobModel

_ACTIVE = (
    BackgroundJobStatus.PENDING.value,
    BackgroundJobStatus.RUNNING.value,
    BackgroundJobStatus.RETRY_SCHEDULED.value,
)
_STATE_BY_STATUS = {
    BackgroundJobStatus.SUCCEEDED.value: GuildClearJobState.COMPLETED,
    BackgroundJobStatus.DEAD_LETTER.value: GuildClearJobState.FAILED,
}
_ADVISORY_LOCK_BITS = 63


class PostgresGuildClearJobs:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def lock(self, guild_id: str, mode: str) -> None:
        digest = hashlib.sha256(f"guild-clear:{guild_id}:{mode}".encode()).digest()
        key = int.from_bytes(digest[:8], "big") >> (64 - _ADVISORY_LOCK_BITS)
        await self.session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": key})

    async def find_active(self, guild_id: str, mode: str) -> GuildClearJobView | None:
        row = await self.session.scalar(
            self._guild_jobs(guild_id)
            .where(
                DurableBackgroundJobModel.status.in_(_ACTIVE),
                DurableBackgroundJobModel.payload["mode"].astext == mode,
            )
            .order_by(DurableBackgroundJobModel.created_at)
            .limit(1)
        )
        return _view(row) if row is not None else None

    async def get(self, guild_id: str, job_id: uuid.UUID) -> GuildClearJobView | None:
        row = await self.session.scalar(
            self._guild_jobs(guild_id).where(DurableBackgroundJobModel.id == job_id)
        )
        return _view(row) if row is not None else None

    @staticmethod
    def _guild_jobs(guild_id: str):
        return select(DurableBackgroundJobModel).where(
            DurableBackgroundJobModel.job_type == BackgroundJobType.GUILD_CLEAR.value,
            DurableBackgroundJobModel.tenant_id == guild_id,
        )


def _view(row: DurableBackgroundJobModel) -> GuildClearJobView:
    state = _STATE_BY_STATUS.get(row.status, GuildClearJobState.RUNNING)
    return GuildClearJobView(row.id, str(row.payload.get("mode", "")), state)
