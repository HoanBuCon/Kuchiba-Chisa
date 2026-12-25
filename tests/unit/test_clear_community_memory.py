"""SEC-04 tests for tenant-scoped, retryable community erasure."""

from __future__ import annotations

import json
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.application.usecases.clear_community_memory import ClearCommunityMemoryUseCase
from app.infrastructure.cache.redis.community_state_store import RedisCommunityStateStore


def _redis(*channel_ids: str) -> SimpleNamespace:
    return SimpleNamespace(
        delete=AsyncMock(), get=AsyncMock(return_value=json.dumps(list(channel_ids)))
    )


def _deleted_keys(redis: SimpleNamespace) -> set[str]:
    return {key for call in redis.delete.await_args_list for key in call.args}


def _use_case(
    *,
    vector_store: SimpleNamespace | None = None,
    redis: SimpleNamespace | None = None,
) -> tuple[ClearCommunityMemoryUseCase, SimpleNamespace]:
    dependencies = SimpleNamespace(
        vector_store=vector_store
        or SimpleNamespace(delete_by_guild=AsyncMock(), delete_by_user=AsyncMock()),
        redis=redis or _redis(),
        erasure_repo=SimpleNamespace(
            create=AsyncMock(return_value=SimpleNamespace(id=uuid.uuid4())),
            finish=AsyncMock(),
        ),
    )
    use_case = ClearCommunityMemoryUseCase(
        vector_store=dependencies.vector_store,
        community_state=RedisCommunityStateStore(dependencies.redis),
        erasure_repo_factory=lambda session: dependencies.erasure_repo,
    )
    return use_case, dependencies


@pytest.mark.asyncio
async def test_clear_community_memory_all_scope_uses_only_tenant_keys() -> None:
    redis = _redis("channel-a", "channel-b")
    use_case, dependencies = _use_case(redis=redis)

    result = await use_case.execute(SimpleNamespace(), guild_id="tenant-a", scope="all")

    assert result["status"] == "completed"
    assert result["stores"]["qdrant"] == "acknowledged"
    assert result["stores"]["redis"] == "acknowledged"
    dependencies.vector_store.delete_by_guild.assert_awaited_once_with(
        "guild_memories", "tenant-a"
    )
    deleted_keys = _deleted_keys(redis)
    assert "chisa:guild:tenant-a:ambient_mood" in deleted_keys
    assert "chisa:guild:tenant-a:channel:channel-a:topic_summary" in deleted_keys
    assert "chisa:guild:tenant-a:channel:channel-a:topic_summary:revision" in deleted_keys
    assert not any("tenant-b" in key for key in deleted_keys)
    assert dependencies.erasure_repo.finish.await_args.kwargs["status"] == "COMPLETED"


@pytest.mark.asyncio
async def test_clear_community_memory_failure_returns_retry_without_false_success() -> None:
    vector_store = SimpleNamespace(
        delete_by_guild=AsyncMock(side_effect=RuntimeError("qdrant unavailable")),
        delete_by_user=AsyncMock(),
    )
    use_case, dependencies = _use_case(vector_store=vector_store)

    result = await use_case.execute(SimpleNamespace(), guild_id="tenant-a", scope="all")

    assert result["status"] == "retry_required"
    assert result["stores"]["failed_store"] == "qdrant"
    assert "redis" not in result["stores"]
    dependencies.redis.delete.assert_not_awaited()
    assert dependencies.erasure_repo.finish.await_args.kwargs["status"] == "RETRY_REQUIRED"


@pytest.mark.asyncio
async def test_clear_community_memory_redis_failure_preserves_qdrant_progress() -> None:
    redis = _redis()
    redis.delete.side_effect = RuntimeError("redis unavailable")
    use_case, dependencies = _use_case(redis=redis)

    result = await use_case.execute(SimpleNamespace(), guild_id="tenant-a", scope="all")

    assert result["status"] == "retry_required"
    assert result["stores"]["qdrant"] == "acknowledged"
    assert result["stores"]["failed_store"] == "redis"
    assert dependencies.erasure_repo.finish.await_args.kwargs["status"] == "RETRY_REQUIRED"


@pytest.mark.asyncio
async def test_clear_community_memory_self_scope_uses_verified_tenant_channel_and_user() -> None:
    use_case, dependencies = _use_case()

    result = await use_case.execute(
        SimpleNamespace(),
        guild_id="tenant-a",
        scope="self",
        channel_id="channel-a",
        user_id="discord-user-a",
    )

    assert result["status"] == "completed"
    dependencies.vector_store.delete_by_user.assert_awaited_once()
    # Each key is dropped with its revision sidecar, so compare the keys named first.
    deleted_keys = {call.args[0] for call in dependencies.redis.delete.await_args_list}
    assert deleted_keys == {
        "chisa:guild:tenant-a:channel:channel-a:topic_summary",
        "chisa:guild:tenant-a:channel:channel-a:topic_summary:revision",
        "chisa:guild:tenant-a:channel:channel-a:rolling_buffer",
        "chisa:guild:tenant-a:channel:channel-a:msg_count",
        "chisa:guild:tenant-a:channel:channel-a:processed_events",
    }
