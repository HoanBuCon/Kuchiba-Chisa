"""Guild-wide erasure for the Discord `/clear` admin modes (IAM-009, SEC-DATA-002)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.application.security.memory_subject import guild_member_key
from app.domain.interfaces.guild_members import IGuildMemberDirectory
from app.shared.utils.user_identity import normalize_user_id_str

COMPLETED = "completed"
RETRY_REQUIRED = "retry_required"

MemberGuard = Callable[[str], Awaitable[bool]]


class GuildClearMode(StrEnum):
    COMMUNITY = "community"
    PRIVATE = "private"
    ALL = "all"


@dataclass(frozen=True)
class GuildClearResult:
    status: str
    members_total: int = 0
    members_pending: int = 0
    members_skipped: int = 0

    @property
    def completed(self) -> bool:
        return self.status == COMPLETED


class ClearGuildMemoryUseCase:
    """Reuses the per-owner and community erasure use cases; owns no deletes itself."""

    def __init__(
        self,
        clear_user: Any,
        clear_community: Any,
        directory_factory: Callable[[AsyncSession], IGuildMemberDirectory],
    ) -> None:
        self.clear_user = clear_user
        self.clear_community = clear_community
        self.directory_factory = directory_factory

    async def execute(
        self,
        session: AsyncSession,
        guild_id: str,
        mode: GuildClearMode,
        member_allowed: MemberGuard,
    ) -> GuildClearResult:
        """Erase one guild's memory; a retry only repeats work that is still pending."""
        community_ok = True
        if mode in (GuildClearMode.COMMUNITY, GuildClearMode.ALL):
            community = await self.clear_community.execute(session, guild_id, scope="all")
            community_ok = community["status"] == COMPLETED
        if mode == GuildClearMode.COMMUNITY:
            return GuildClearResult(COMPLETED if community_ok else RETRY_REQUIRED)

        members = await self._erase_members(session, guild_id, member_allowed)
        done = community_ok and members.members_pending == 0
        return GuildClearResult(
            COMPLETED if done else RETRY_REQUIRED,
            members.members_total,
            members.members_pending,
            members.members_skipped,
        )

    async def _erase_members(
        self, session: AsyncSession, guild_id: str, member_allowed: MemberGuard
    ) -> GuildClearResult:
        member_ids = await self.directory_factory(session).member_ids(guild_id)
        pending = skipped = 0
        for member_id in member_ids:
            if not await member_allowed(member_id):
                skipped += 1
                continue
            owner = normalize_user_id_str(guild_member_key(guild_id, member_id))
            result = await self.clear_user.execute(session, owner)
            if result["status"] != COMPLETED:
                pending += 1
        return GuildClearResult(COMPLETED, len(member_ids), pending, skipped)
