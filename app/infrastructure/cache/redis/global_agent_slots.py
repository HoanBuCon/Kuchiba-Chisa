"""Cross-process Agentic turn slots as expiring leases in a Redis sorted set (AGT-012)."""

from __future__ import annotations

from typing import Any

LEASES_KEY = "chat:v2:agent-bulkhead:leases"


class RedisGlobalAgentSlots:
    def __init__(self, redis: Any) -> None:
        self._redis = redis

    async def try_acquire(self, lease_id: str, limit: int, ttl_seconds: int) -> bool:
        return await self._redis.acquire_lease(LEASES_KEY, lease_id, limit, ttl_seconds)

    async def release(self, lease_id: str) -> None:
        await self._redis.release_lease(LEASES_KEY, lease_id)
