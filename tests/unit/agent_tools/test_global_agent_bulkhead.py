"""Cross-process limit of Agentic turns, with leases that expire (AGT-012)."""

import pytest

from app.application.agent_bulkhead import AgentBulkhead
from app.application.chat_turns import EVENT_STARTED, AdvancedTurnService
from app.domain.interfaces.observability import CounterSignal
from app.domain.models.thread import ChatMode
from app.domain.services.chisa_voice import AGENTIC_BUSY_NOTICE
from app.infrastructure.cache.redis.global_agent_slots import LEASES_KEY, RedisGlobalAgentSlots
from tests.unit.agent_tools.test_agent_budget_progress import RecordingTelemetry
from tests.unit.agent_tools.test_agent_runtime import _events, _rag, _request, _runtime
from tests.unit.test_chat_turns import Composer, Flow, Threads

AGENTIC = {"mode_override": ChatMode.AGENTIC, "can_use_agentic": True}
LEASE_TTL = 180


class FakeLeases:
    """Same contract as the Lua script: purge expired, refuse at the limit, else add."""

    def __init__(self) -> None:
        self.now = 0.0
        self.expiry: dict[str, float] = {}
        self.fail = False

    async def acquire_lease(self, key, lease_id, limit, ttl):
        if self.fail:
            raise ConnectionError("redis down")
        self.expiry = {k: v for k, v in self.expiry.items() if v > self.now}
        if len(self.expiry) >= limit:
            return False
        self.expiry[lease_id] = self.now + ttl
        return True

    async def release_lease(self, key, lease_id):
        if self.fail:
            raise ConnectionError("redis down")
        self.expiry.pop(lease_id, None)


def _bulkhead(redis: FakeLeases, limit: int = 4, global_limit: int = 1, telemetry=None):
    return AgentBulkhead(limit, telemetry, RedisGlobalAgentSlots(redis), global_limit)


def _service(bulkhead: AgentBulkhead) -> AdvancedTurnService:
    runtime, _, limits = _runtime([[_rag()]])
    return AdvancedTurnService(
        Threads(), Flow(), Composer(), agent=runtime, agent_limits=limits, agent_bulkhead=bulkhead
    )


async def test_a_full_global_limit_refuses_and_gives_the_process_slot_back() -> None:
    redis, telemetry = FakeLeases(), RecordingTelemetry()
    bulkhead = _bulkhead(redis, telemetry=telemetry)

    first = await bulkhead.acquire()
    second = await bulkhead.acquire()

    assert first is not None and second is None
    assert (CounterSignal.AGENT_BULKHEAD_REJECTIONS, "global", 1) in telemetry.counts
    # Only the first lease still holds a process slot: three more fit under the limit of 4.
    assert [bulkhead.try_acquire() for _ in range(4)] == [True, True, True, False]


async def test_release_frees_the_global_slot() -> None:
    redis = FakeLeases()
    bulkhead = _bulkhead(redis)
    lease = await bulkhead.acquire()

    await bulkhead.release_lease(lease)

    assert redis.expiry == {}
    assert await bulkhead.acquire() is not None


async def test_an_expired_lease_frees_its_slot() -> None:
    redis = FakeLeases()
    bulkhead = _bulkhead(redis, limit=2)
    assert await bulkhead.acquire() is not None
    assert await bulkhead.acquire() is None

    redis.now += LEASE_TTL + 1

    assert await bulkhead.acquire() is not None


async def test_redis_errors_fail_open_to_the_process_limit() -> None:
    redis = FakeLeases()
    redis.fail = True
    bulkhead = _bulkhead(redis, limit=1)

    lease = await bulkhead.acquire()

    assert lease is not None and lease.global_lease_id is None
    assert await bulkhead.acquire() is None
    await bulkhead.release_lease(lease)
    assert await bulkhead.acquire() is not None


async def test_a_failed_release_does_not_raise_and_still_frees_the_process_slot() -> None:
    redis = FakeLeases()
    bulkhead = _bulkhead(redis, limit=1, global_limit=2)
    lease = await bulkhead.acquire()
    redis.fail = True

    await bulkhead.release_lease(lease)

    redis.fail = False
    assert bulkhead.try_acquire()


async def test_global_limit_zero_leaves_only_the_process_limit() -> None:
    redis = FakeLeases()
    bulkhead = _bulkhead(redis, global_limit=0)

    lease = await bulkhead.acquire()

    assert lease is not None and lease.global_lease_id is None
    assert redis.expiry == {}


async def test_a_turn_refused_globally_runs_as_advanced_with_the_notice() -> None:
    redis = FakeLeases()
    bulkhead = _bulkhead(redis)
    assert await bulkhead.acquire() is not None

    events = await _events(_service(bulkhead), _request(**AGENTIC))

    started = next(e for e in events if e.type == EVENT_STARTED).data
    assert started["mode_effective"] == "advanced"
    assert started["downgrade_reason"] == "agentic_busy"
    assert started["notice"] == AGENTIC_BUSY_NOTICE
    assert len(redis.expiry) == 1
    assert [bulkhead.try_acquire() for _ in range(4)] == [True, True, True, False]


async def test_a_finished_turn_returns_both_slots() -> None:
    redis = FakeLeases()
    bulkhead = _bulkhead(redis)

    await _events(_service(bulkhead), _request(**AGENTIC))

    assert redis.expiry == {}
    assert [bulkhead.try_acquire() for _ in range(4)] == [True] * 4


def test_the_adapter_uses_one_shared_key() -> None:
    assert LEASES_KEY.startswith("chat:v2:")


@pytest.mark.parametrize("limit", [1, 3])
async def test_the_global_limit_counts_leases_across_bulkheads(limit: int) -> None:
    redis = FakeLeases()
    processes = [_bulkhead(redis, global_limit=limit) for _ in range(4)]

    granted = [await p.acquire() is not None for p in processes]

    assert granted.count(True) == limit
