"""Runs the guild-wide erasure of Discord `/clear` off the request path (IAM-009, REL-004)."""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.application.security.chat_admission import WorkloadTargetDeniedError
from app.application.usecases.clear_guild_memory import (
    ClearGuildMemoryUseCase,
    GuildClearMode,
    MemberGuard,
)
from app.domain.models.background_job import BackgroundJobType, ClaimedBackgroundJob
from app.domain.value_objects.principal import PrincipalContext
from app.infrastructure.background.job_handlers import DurableJobPayloadError
from app.infrastructure.logging.logger import get_logger

log = get_logger(__name__)

GUILD_ADMIN_SUBJECT = "discord-guild-admin"


class GuildClearIncompleteError(RuntimeError):
    """Some erasure is still pending, so the durable queue must run the job again."""


class GuildClearJobHandler:
    """The enqueuing request already authorized the clear; the job only erases that guild."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        use_case: ClearGuildMemoryUseCase,
        admission: Any,
    ) -> None:
        self._sessions = session_factory
        self._use_case = use_case
        self._admission = admission

    async def handle(self, job: ClaimedBackgroundJob) -> None:
        if job.job_type is not BackgroundJobType.GUILD_CLEAR or job.payload_version != 1:
            raise DurableJobPayloadError("job type or payload version mismatch")
        guild_id = job.tenant_id
        if not guild_id or job.payload.get("guild_id") != guild_id:
            raise DurableJobPayloadError("job payload scope does not match trusted envelope")
        try:
            mode = GuildClearMode(str(job.payload.get("mode", "")))
        except ValueError as error:
            raise DurableJobPayloadError("invalid mode") from error

        async with self._sessions() as session:
            result = await self._use_case.execute(
                session, guild_id, mode, self._member_guard(session, guild_id)
            )
            # Progress is kept even when a retry is needed, so the next attempt has less to do.
            await session.commit()
        log.info(
            "Guild clear job finished",
            mode=mode.value,
            completed=result.completed,
            members=result.members_total,
            members_pending=result.members_pending,
            members_skipped=result.members_skipped,
        )
        if not result.completed:
            raise GuildClearIncompleteError("guild erasure has pending steps")

    def _member_guard(self, session: AsyncSession, guild_id: str) -> MemberGuard:
        bot = PrincipalContext(
            subject_id=GUILD_ADMIN_SUBJECT,
            tenant_id=guild_id,
            channel_id=None,
            source="discord",
            kind="workload",
            scopes=frozenset(),
            authentication="workload",
        )

        async def member_allowed(discord_user_id: str) -> bool:
            try:
                await self._admission.ensure_workload_target_allowed(
                    session, bot, discord_user_id
                )
            except WorkloadTargetDeniedError:
                return False
            return True

        return member_allowed
