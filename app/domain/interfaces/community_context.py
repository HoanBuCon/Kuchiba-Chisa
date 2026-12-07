"""Port for the shared state a community turn reads and updates (CONV-005)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol
from uuid import UUID

from app.domain.models.community_context import ChannelState


class ICommunityContext(Protocol):
    async def load(self, guild_id: str, channel_id: str) -> ChannelState:
        """Empty state when nothing is stored or the store cannot be read."""
        ...

    async def record_turn(
        self,
        *,
        guild_id: str,
        channel_id: str,
        turn_id: UUID,
        owner: str,
        speaker_name: str,
        question: str,
        answer: str,
        ambient_delta: Mapping[str, float],
    ) -> None:
        """Idempotent per turn_id; never raises, because the answer is already stored."""
        ...
