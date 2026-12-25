"""Pins the Redis keys of v2 community state: a changed byte orphans stored data."""

from __future__ import annotations

import uuid
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import AsyncMock

import pytest

from app.application.usecases.clear_community_memory import ClearCommunityMemoryUseCase
from app.domain.models.community_state import CommunityTurn
from app.domain.services.community.topic_summarizer import CommunityTopicSummarizer
from app.infrastructure.cache.redis.community_keys import (
    ambient_mood_key,
    channel_prefix,
    community_channels_key,
    topic_summary_key,
)
from app.infrastructure.cache.redis.community_state_store import RedisCommunityStateStore

CHANNEL = "chisa:guild:g:channel:c"


def test_key_builders_are_pinned() -> None:
    assert ambient_mood_key("g") == "chisa:guild:g:ambient_mood"
    assert community_channels_key("g") == "chisa:guild:g:community_channels"
    assert channel_prefix("g", "c") == CHANNEL
    assert topic_summary_key("g", "c") == f"{CHANNEL}:topic_summary"
    # The v1 reader and the v2 reader must keep addressing the same value.
    assert CommunityTopicSummarizer.summary_cache_key("c", "g") == topic_summary_key("g", "c")


@pytest.mark.asyncio
async def test_state_store_keys_are_pinned() -> None:
    client = SimpleNamespace(
        eval=AsyncMock(return_value=[1, 1]), mget=AsyncMock(return_value=[None] * 4)
    )
    store = RedisCommunityStateStore(cast(Any, client))

    await store.apply_turn(guild_id="g", channel_id="c", turn=CommunityTurn("e", {}, {}, {}))
    await store.snapshot(guild_id="g", channel_id="c")
    await store.publish_summary(guild_id="g", channel_id="c", source_revision=1, summary="s")

    applied, published = (call.args for call in client.eval.await_args_list)
    assert applied[2:7] == (
        f"{CHANNEL}:rolling_buffer",
        f"{CHANNEL}:msg_count",
        "chisa:guild:g:ambient_mood",
        "chisa:guild:g:community_channels",
        f"{CHANNEL}:processed_events",
    )
    assert client.mget.await_args.args == (
        f"{CHANNEL}:msg_count",
        f"{CHANNEL}:rolling_buffer",
        f"{CHANNEL}:topic_summary",
        f"{CHANNEL}:topic_summary:revision",
    )
    assert published[2:5] == (
        f"{CHANNEL}:topic_summary",
        f"{CHANNEL}:topic_summary:revision",
        f"{CHANNEL}:msg_count",
    )


@pytest.mark.asyncio
async def test_erasure_deletes_exactly_the_keys_the_store_writes() -> None:
    client = SimpleNamespace(delete=AsyncMock(), get=AsyncMock(return_value='["c"]'))
    repo = SimpleNamespace(
        create=AsyncMock(return_value=SimpleNamespace(id=uuid.uuid4())), finish=AsyncMock()
    )
    use_case = ClearCommunityMemoryUseCase(
        vector_store=cast(Any, SimpleNamespace(delete_by_guild=AsyncMock())),
        community_state=RedisCommunityStateStore(cast(Any, client)),
        erasure_repo_factory=lambda session: repo,
    )

    await use_case.execute(cast(Any, SimpleNamespace()), guild_id="g", scope="all")

    client.get.assert_awaited_once_with(community_channels_key("g"))
    prefix = channel_prefix("g", "c")
    assert {call.args[0] for call in client.delete.await_args_list} == {
        ambient_mood_key("g"),
        community_channels_key("g"),
        f"{prefix}:topic_summary",
        f"{prefix}:topic_summary:revision",
        f"{prefix}:rolling_buffer",
        f"{prefix}:msg_count",
        f"{prefix}:processed_events",
    }
