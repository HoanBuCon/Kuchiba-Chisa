"""Queues the durable guild erasure behind Discord `/clear` (IAM-009, SEC-DATA-002, REL-004)."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.interfaces.background_jobs import IDurableBackgroundJobQueue
from app.domain.interfaces.guild_clear_jobs import (
    GuildClearJobState,
    GuildClearJobView,
    IGuildClearJobs,
)
from app.domain.interfaces.repositories import IUserRepository
from app.domain.models.background_job import (
    BackgroundJobSubmission,
    BackgroundJobType,
    GuildClearPayload,
)
from app.shared.utils.user_identity import normalize_user_id

# A clear that stops halfway is safe to repeat, so a few attempts ride out a store outage.
GUILD_CLEAR_MAX_ATTEMPTS = 5


def guild_clear_principal(guild_id: str) -> uuid.UUID:
    """Owner of the job row; never a member key, so erasing members cannot cascade onto it."""
    return normalize_user_id(f"guild-clear:{guild_id}")


@dataclass(frozen=True)
class GuildClearTicket:
    job: GuildClearJobView
    already_queued: bool


class RequestGuildClearUseCase:
    """One job per guild and mode at a time; a repeated request joins the one in flight."""

    def __init__(
        self,
        queue: IDurableBackgroundJobQueue,
        jobs_factory: Callable[[AsyncSession], IGuildClearJobs],
        user_repo_factory: Callable[[AsyncSession], IUserRepository],
    ) -> None:
        self.queue = queue
        self.jobs_factory = jobs_factory
        self.user_repo_factory = user_repo_factory

    async def execute(self, session: AsyncSession, guild_id: str, mode: str) -> GuildClearTicket:
        jobs = self.jobs_factory(session)
        await jobs.lock(guild_id, mode)
        active = await jobs.find_active(guild_id, mode)
        if active is not None:
            return GuildClearTicket(active, already_queued=True)

        principal_id = guild_clear_principal(guild_id)
        await self.user_repo_factory(session).get_or_create_user(principal_id)
        job_id = await self.queue.enqueue(
            session,
            BackgroundJobSubmission(
                job_type=BackgroundJobType.GUILD_CLEAR,
                idempotency_key=f"guild-clear:{guild_id}:{mode}:{uuid.uuid4().hex}",
                payload=GuildClearPayload(guild_id, mode).as_json(),
                principal_id=principal_id,
                tenant_id=guild_id,
                max_attempts=GUILD_CLEAR_MAX_ATTEMPTS,
            ),
        )
        return GuildClearTicket(
            GuildClearJobView(job_id, mode, GuildClearJobState.RUNNING), already_queued=False
        )

    async def status(
        self, session: AsyncSession, guild_id: str, job_id: uuid.UUID
    ) -> GuildClearJobView | None:
        """The job only when it belongs to this guild, so ids from other guilds read as unknown."""
        return await self.jobs_factory(session).get(guild_id, job_id)
