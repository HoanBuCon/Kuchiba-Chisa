"""Port for listing the members the bot has seen in one guild."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class GuildMember:
    """One member of a guild, with the Private channels that hold separate memory of them."""

    discord_user_id: str
    private_channel_ids: tuple[str, ...] = ()


class IGuildMemberDirectory(Protocol):
    async def members(self, guild_id: str) -> list[GuildMember]:
        """Members mapped under exactly this guild or its channels, never any other tenant."""
        ...
