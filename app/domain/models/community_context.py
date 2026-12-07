"""What a guild channel in community mode adds to a v2 turn (CONV-005)."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class CommunityLine:
    """One recent channel message, as the bot saw it: untrusted content."""

    speaker_name: str
    content: str
    is_bot: bool = False
    created_at: str | None = None
    reply_to_speaker: str | None = None


@dataclass(frozen=True)
class CommunityRequest:
    """The guild context of a turn; ids come from the verified workload credential."""

    guild_id: str
    channel_id: str
    speaker_name: str
    channel_name: str | None = None
    guild_name: str | None = None
    lines: tuple[CommunityLine, ...] = field(default=())


@dataclass(frozen=True)
class CommunityPrompt:
    """Sanitized, fenced pieces the Composer hands to the protected context builder."""

    speaker_name: str
    channel_name: str | None
    guild_name: str | None
    transcript: str
    topic_summary: str | None
    ambient: str | None


@dataclass(frozen=True)
class ChannelState:
    """Shared state of one channel: the rolling topic summary and the decayed ambient mood."""

    topic_summary: str | None = None
    ambient: dict[str, float] | None = None
