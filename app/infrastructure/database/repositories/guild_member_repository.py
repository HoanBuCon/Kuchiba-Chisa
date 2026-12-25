"""Lists the Discord members mapped under one guild."""

from __future__ import annotations

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.interfaces.guild_members import GuildMember
from app.infrastructure.database.models.owned_schema import discord_users

# The bot files a Private row as "<guild>:ch:<channel>" (discord/src/services/memoryScope.js).
CHANNEL_SEPARATOR = ":ch:"


class GuildMemberRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def members(self, guild_id: str) -> list[GuildMember]:
        channel_prefix = f"{guild_id}{CHANNEL_SEPARATOR}"
        rows = await self.session.execute(
            select(discord_users.c.discord_user_id, discord_users.c.discord_guild_id)
            .where(
                or_(
                    discord_users.c.discord_guild_id == guild_id,
                    discord_users.c.discord_guild_id.startswith(channel_prefix, autoescape=True),
                )
            )
            .order_by(discord_users.c.id)
        )
        channels: dict[str, list[str]] = {}
        for discord_user_id, scope in rows:
            seen = channels.setdefault(discord_user_id, [])
            if scope.startswith(channel_prefix):
                seen.append(scope.removeprefix(channel_prefix))
        return [GuildMember(user_id, tuple(ids)) for user_id, ids in channels.items()]
