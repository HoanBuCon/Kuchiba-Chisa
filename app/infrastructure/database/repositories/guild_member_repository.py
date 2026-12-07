"""Lists the Discord members mapped under one guild."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.database.models.owned_schema import discord_users


class GuildMemberRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def member_ids(self, guild_id: str) -> list[str]:
        rows = await self.session.execute(
            select(discord_users.c.discord_user_id)
            .where(discord_users.c.discord_guild_id == guild_id)
            .order_by(discord_users.c.id)
        )
        return [row[0] for row in rows]
