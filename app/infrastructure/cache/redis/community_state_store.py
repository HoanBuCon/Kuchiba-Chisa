"""Atomic Redis implementation of guild/channel shared state."""

from __future__ import annotations

import json
from collections.abc import Awaitable, Mapping
from typing import cast

import redis.asyncio as aioredis

from app.domain.interfaces.community_state import ICommunityStateStore
from app.domain.models.community_state import (
    CommunityMutationResult,
    CommunityStateSnapshot,
    CommunityTurn,
)
from app.domain.services.community.ambient_manager import AmbientMoodManager
from app.infrastructure.cache.redis.community_keys import (
    ambient_mood_key,
    channel_prefix,
    community_channels_key,
)


class RedisCommunityStateStore(ICommunityStateStore):
    _APPLY_TURN_LUA = """
    if redis.call('SISMEMBER', KEYS[5], ARGV[1]) == 1 then
        return {0, tonumber(redis.call('GET', KEYS[2]) or '0')}
    end
    local buffer = {}
    local raw_buffer = redis.call('GET', KEYS[1])
    if raw_buffer then buffer = cjson.decode(raw_buffer) end
    table.insert(buffer, cjson.decode(ARGV[2]))
    table.insert(buffer, cjson.decode(ARGV[3]))
    local max_messages = tonumber(ARGV[6])
    while #buffer > max_messages do table.remove(buffer, 1) end

    local count = redis.call('INCR', KEYS[2])
    redis.call('SET', KEYS[1], cjson.encode(buffer), 'EX', tonumber(ARGV[5]))
    redis.call('EXPIRE', KEYS[2], tonumber(ARGV[5]))
    redis.call('SADD', KEYS[5], ARGV[1])
    redis.call('EXPIRE', KEYS[5], tonumber(ARGV[5]))

    local channels = {}
    local raw_channels = redis.call('GET', KEYS[4])
    if raw_channels then channels = cjson.decode(raw_channels) end
    local found = false
    for _, channel in ipairs(channels) do
        if channel == ARGV[4] then found = true end
    end
    if not found then table.insert(channels, ARGV[4]) end
    redis.call('SET', KEYS[4], cjson.encode(channels), 'EX', tonumber(ARGV[5]))

    local delta = cjson.decode(ARGV[7])
    local baseline = cjson.decode(ARGV[9])
    local half_life = tonumber(ARGV[10])
    local redis_time = redis.call('TIME')
    local now = tonumber(redis_time[1]) + tonumber(redis_time[2]) / 1000000
    local ambient = {}
    local ambient_revision = 0
    local decay_factor = 1
    local raw_ambient = redis.call('GET', KEYS[3])
    if raw_ambient then
        ambient = cjson.decode(raw_ambient)
        ambient_revision = tonumber(ambient['state_revision'] or '0')
        local elapsed = math.max(0, now - tonumber(ambient['last_updated_at'] or now))
        decay_factor = math.pow(0.5, elapsed / half_life)
    end
    for name, base in pairs(baseline) do
        local stored = tonumber(ambient[name] or base)
        local decayed = base + (stored - base) * decay_factor
        local value = decayed + tonumber(delta[name] or '0')
        ambient[name] = math.max(0, math.min(1, value))
        ambient['raw_' .. name] = nil
    end
    ambient['state_revision'] = ambient_revision + 1
    ambient['last_updated_at'] = now
    redis.call('SET', KEYS[3], cjson.encode(ambient), 'EX', tonumber(ARGV[8]))
    return {1, count}
    """

    _PUBLISH_SUMMARY_LUA = """
    local current = tonumber(redis.call('GET', KEYS[2]) or '0')
    local channel_revision = tonumber(redis.call('GET', KEYS[3]) or '0')
    local incoming = tonumber(ARGV[2])
    if current >= incoming or channel_revision ~= incoming then return 0 end
    redis.call('SET', KEYS[1], ARGV[1], 'EX', tonumber(ARGV[3]))
    redis.call('SET', KEYS[2], ARGV[2], 'EX', tonumber(ARGV[3]))
    return 1
    """

    # Integration tests derive channel keys through the store.
    _prefix = staticmethod(channel_prefix)

    def __init__(
        self,
        client: aioredis.Redis,
        *,
        ttl_seconds: int = 7 * 24 * 3600,
        ambient_ttl_seconds: int = 2 * 3600,
        max_messages: int = 60,
        ambient_baseline: Mapping[str, float] | None = None,
        ambient_half_life_seconds: float = AmbientMoodManager.HALF_LIFE_SECONDS,
    ) -> None:
        self._ambient_baseline = dict(ambient_baseline or AmbientMoodManager.KUUDERE_BASELINE)
        self._ambient_half_life = ambient_half_life_seconds
        self._client = client
        self._ttl_seconds = ttl_seconds
        self._ambient_ttl_seconds = ambient_ttl_seconds
        self._max_messages = max_messages

    async def apply_turn(
        self, *, guild_id: str, channel_id: str, turn: CommunityTurn
    ) -> CommunityMutationResult:
        prefix = channel_prefix(guild_id, channel_id)
        result = await cast(
            Awaitable[list[int]],
            self._client.eval(
                self._APPLY_TURN_LUA,
                5,
                f"{prefix}:rolling_buffer",
                f"{prefix}:msg_count",
                ambient_mood_key(guild_id),
                community_channels_key(guild_id),
                f"{prefix}:processed_events",
                turn.event_id,
                json.dumps(turn.user_message, ensure_ascii=False),
                json.dumps(turn.assistant_message, ensure_ascii=False),
                channel_id,
                str(self._ttl_seconds),
                str(self._max_messages),
                json.dumps(turn.ambient_delta),
                str(self._ambient_ttl_seconds),
                json.dumps(self._ambient_baseline),
                str(self._ambient_half_life),
            ),
        )
        applied, count = int(result[0]), int(result[1])
        return CommunityMutationResult(
            applied=bool(applied),
            state_revision=count,
            message_count=count,
        )

    async def snapshot(
        self, *, guild_id: str, channel_id: str
    ) -> CommunityStateSnapshot:
        prefix = channel_prefix(guild_id, channel_id)
        values = await cast(
            Awaitable[list[str | None]],
            self._client.mget(
                f"{prefix}:msg_count",
                f"{prefix}:rolling_buffer",
                f"{prefix}:topic_summary",
                f"{prefix}:topic_summary:revision",
            ),
        )
        count = int(values[0] or 0)
        raw_messages = json.loads(values[1]) if values[1] else []
        messages = raw_messages if isinstance(raw_messages, list) else []
        return CommunityStateSnapshot(
            state_revision=count,
            message_count=count,
            messages=messages,
            topic_summary=values[2],
            topic_summary_revision=int(values[3] or 0),
        )

    async def publish_summary(
        self,
        *,
        guild_id: str,
        channel_id: str,
        source_revision: int,
        summary: str,
    ) -> bool:
        prefix = channel_prefix(guild_id, channel_id)
        result = await cast(
            Awaitable[int],
            self._client.eval(
                self._PUBLISH_SUMMARY_LUA,
                3,
                f"{prefix}:topic_summary",
                f"{prefix}:topic_summary:revision",
                f"{prefix}:msg_count",
                summary,
                str(source_revision),
                str(self._ttl_seconds),
            ),
        )
        return bool(result)
