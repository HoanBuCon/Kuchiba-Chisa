"""Redis key layout of v2 shared community state (STD-DATA-006)."""


def ambient_mood_key(guild_id: str) -> str:
    return f"chisa:guild:{guild_id}:ambient_mood"


def community_channels_key(guild_id: str) -> str:
    return f"chisa:guild:{guild_id}:community_channels"


def channel_prefix(guild_id: str, channel_id: str) -> str:
    return f"chisa:guild:{guild_id}:channel:{channel_id}"


def topic_summary_key(guild_id: str, channel_id: str) -> str:
    return f"{channel_prefix(guild_id, channel_id)}:topic_summary"
