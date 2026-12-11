"""Expiry of the Discord interaction log, swept on the guest retention timer (SEC-DATA-003)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any

from sqlalchemy import delete, select

from app.infrastructure.database.models.owned_schema import discord_interactions

SWEEP_LABEL = "discord_interactions"


class PostgresDiscordInteractionPurger:
    def __init__(self, session_factory: Callable[[], Any]) -> None:
        self._sessions = session_factory

    async def purge_batch(self, cutoff: datetime, limit: int) -> int:
        expired = (
            select(discord_interactions.c.id)
            .where(discord_interactions.c.created_at < cutoff)
            .order_by(discord_interactions.c.created_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        async with self._sessions() as session:
            result = await session.execute(
                delete(discord_interactions).where(discord_interactions.c.id.in_(expired))
            )
            await session.commit()
            return int(result.rowcount or 0)
