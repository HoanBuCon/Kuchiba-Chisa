"""Port for listing the members the bot has seen in one guild."""

from __future__ import annotations

from typing import Protocol


class IGuildMemberDirectory(Protocol):
    async def member_ids(self, guild_id: str) -> list[str]:
        """Discord user ids mapped under exactly this guild, never any other tenant."""
        ...
