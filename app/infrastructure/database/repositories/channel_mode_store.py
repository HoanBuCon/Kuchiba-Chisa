"""Postgres store for the per-channel mode ceiling (MODE-009)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.domain.models.thread import ChatMode
from app.infrastructure.database.models.thread import ChannelModeCeilingModel


class PostgresChannelModeCeilings:
    def __init__(self, session_factory: Callable[[], Any]) -> None:
        self._sessions = session_factory

    async def get(self, guild_id: str, channel_id: str) -> ChatMode | None:
        async with self._sessions() as session:
            value = await session.scalar(
                select(ChannelModeCeilingModel.ceiling).where(
                    ChannelModeCeilingModel.guild_id == guild_id,
                    ChannelModeCeilingModel.channel_id == channel_id,
                )
            )
        return ChatMode(value) if value else None

    async def put(self, guild_id: str, channel_id: str, ceiling: ChatMode) -> None:
        upsert = insert(ChannelModeCeilingModel).values(
            guild_id=guild_id, channel_id=channel_id, ceiling=ceiling.value
        )
        upsert = upsert.on_conflict_do_update(
            index_elements=[ChannelModeCeilingModel.guild_id, ChannelModeCeilingModel.channel_id],
            set_={"ceiling": ceiling.value},
        )
        async with self._sessions() as session:
            await session.execute(upsert)
            await session.commit()
