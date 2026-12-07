"""Interrupt and resume of the Agentic loop (AGT-008, MODE-005, CH-001)."""

import asyncio
import json
from dataclasses import replace
from uuid import UUID, uuid4

import pytest

from app.application.agent_bulkhead import AgentBulkhead
from app.application.chat_turns import (
    EVENT_COMPLETED,
    EVENT_INTERRUPT,
    AdvancedTurnService,
    TurnRequest,
)
from app.domain.interfaces.agent_runtime import AgentCheckpoint, AgentStopReason
from app.domain.interfaces.observability import CounterSignal, NoopOperationalTelemetry
from app.domain.models.thread import ChatMode
from app.domain.services.agent_runtime.limits import AgentLimits
from app.domain.services.agent_tools.registry import AgentTool, ToolRegistry
from app.infrastructure.cache.redis.agent_checkpoint_store import RedisAgentCheckpointStore
from tests.unit.agent_tools.test_agent_runtime import (
    QUESTION,
    QueryArgs,
    _call,
    _evidence,
    _rag,
    _runtime,
)
from tests.unit.test_chat_turns import Composer, Flow, Threads

ASK = "Senpai muốn tìm cả thoại không?"
ASK_CALL = _call("ask_user", {"question": ASK})
TTL = 120


class Store:
    """In-memory stand-in for the Redis store; `expire` plays the time to live running out."""

    def __init__(self) -> None:
        self.saved: dict[UUID, tuple[AgentCheckpoint, int]] = {}

    async def put(self, thread_id, checkpoint, ttl_seconds):
        self.saved[thread_id] = (checkpoint, ttl_seconds)

    async def take(self, thread_id):
        found = self.saved.pop(thread_id, None)
        return found[0] if found else None

    async def discard(self, thread_id):
        return self.saved.pop(thread_id, None) is not None

    def expire(self) -> None:
        self.saved.clear()


class Telemetry(NoopOperationalTelemetry):
    def __init__(self) -> None:
        self.interrupts: list[str] = []

    def count(self, signal, dimensions=None, value=1):
        if signal is CounterSignal.AGENT_INTERRUPTS:
            self.interrupts.append(dimensions.outcome)


def _stack(script, *, registry=None, store=None, limits=None, bulkhead=None):
    runtime, llm, limits = _runtime(
        script, registry=registry, limits=limits, link=lambda q: ("Nobody",)
    )
    store = Store() if store is None else store
    telemetry = Telemetry()
    threads, composer = Threads(), Composer()
    service = AdvancedTurnService(
        threads,
        Flow(),
        composer,
        agent=runtime,
        agent_limits=limits,
        agent_checkpoints=store,
        agent_bulkhead=bulkhead,
        interrupt_ttl_seconds=TTL,
        telemetry=telemetry,
    )
    return service, threads, composer, store, llm, telemetry


def _request(thread_id=None, message="Tacet Field là gì?", **changes) -> TurnRequest:
    base = TurnRequest(
        owner="u",
        channel="web",
        message=message,
        turn_id=uuid4(),
        thread_id=thread_id,
        mode_override=ChatMode.AGENTIC,
        can_use_agentic=True,
    )
    return replace(base, **changes)


async def _events(service, request):
    return [event async for event in service.run(request)]


async def _first_turn(service, threads):
    """Plays the turn that asks; returns its events and the thread it created."""
    thread = await threads.create("u", "web", ChatMode.AGENTIC)
    return await _events(service, _request(thread.id)), thread


async def test_planner_can_ask_and_the_loop_stops_with_a_checkpoint() -> None:
    runtime, llm, limits = _runtime([[_rag()], [ASK_CALL]], link=lambda q: ("Nobody",))

    run = await runtime.run(QUESTION, limits.new_budget(), can_ask=True)

    assert run.stop_reason is AgentStopReason.INTERRUPTED
    checkpoint = run.checkpoint
    assert (checkpoint.question, checkpoint.ask) == (QUESTION, ASK)
    assert [entry.evidence_id for entry in checkpoint.entries] == ["advanced_rag:1"]
    assert (checkpoint.planner_calls, checkpoint.tool_calls) == (2, 1)
    assert "ask_user" in llm.offered(0)


async def test_asking_is_not_offered_without_permission_or_on_the_last_call() -> None:
    limits = AgentLimits(max_llm_calls=3)
    runtime, llm, _ = _runtime([[_rag()], [ASK_CALL]], link=lambda q: ("Nobody",), limits=limits)

    run = await runtime.run(QUESTION, limits.new_budget())
    assert "ask_user" not in llm.offered(0)
    assert run.checkpoint is None

    runtime, llm, _ = _runtime([[_rag()], [ASK_CALL]], link=lambda q: ("Nobody",), limits=limits)
    await runtime.run(QUESTION, limits.new_budget(), can_ask=True)
    assert llm.offered(1) == ["finish"]


async def test_an_empty_or_oversized_question_goes_back_to_the_planner() -> None:
    blank, long = {"question": "   "}, {"question": "x" * 500}
    script = [[_call("ask_user", blank)], [_call("ask_user", long)]]
    runtime, llm, limits = _runtime(script, link=lambda q: ("Nobody",))

    run = await runtime.run(QUESTION, limits.new_budget(), can_ask=True)

    assert 'tool="ask_user" kind="invalid_arguments"' in llm.prompts[1].user_message
    assert run.checkpoint is None


async def test_resume_continues_the_ledger_and_the_counters() -> None:
    first, _, limits = _runtime([[_rag()], [ASK_CALL]], link=lambda q: ("Nobody",))
    asked = await first.run(QUESTION, limits.new_budget(), can_ask=True)
    second, llm, _ = _runtime(
        [[_call("search_lore", {"query": "dialogue"})], [_call("finish", {})]],
        link=lambda q: ("Nobody",),
    )

    run = await second.run(
        "có, tìm cả thoại", limits.new_budget(), resume=asked.checkpoint, can_ask=True
    )

    scratchpad = llm.prompts[0].user_message
    assert QUESTION in scratchpad
    assert "<user_reply>có, tìm cả thoại</user_reply>" in scratchpad
    assert f"<assistant_question>{ASK}</assistant_question>" in scratchpad
    assert "advanced_rag:1" in scratchpad
    assert [entry.tool for entry in run.entries] == ["advanced_rag", "search_lore"]
    assert (run.planner_calls, run.tool_calls) == (4, 2)
    # A resumed loop may not ask again, so two replies can never ping-pong.
    assert "ask_user" not in llm.offered(0)


async def test_interrupt_turn_asks_in_chisa_voice_and_skips_the_composer() -> None:
    service, threads, composer, store, llm, telemetry = _stack([[_rag()], [ASK_CALL]])

    events, thread = await _first_turn(service, threads)

    kinds = [event.type for event in events]
    assert kinds.index(EVENT_INTERRUPT) < kinds.index(EVENT_COMPLETED)
    interrupt = next(event for event in events if event.type == EVENT_INTERRUPT)
    assert interrupt.data["prompt"].endswith(ASK)
    assert interrupt.data["prompt"].startswith("Em cần hỏi lại Senpai")
    assert interrupt.data["options"] == [] and interrupt.data["expires_at"]
    assert composer.calls == []
    record = threads.turns[0]
    assert record.status == "interrupted" and record.degraded == ()
    assert ASK in record.answer
    assert store.saved[thread.id][1] == TTL


async def test_interrupt_event_carries_no_prompt_or_evidence_text() -> None:
    service, threads, _, _, llm, _ = _stack([[_rag()], [ASK_CALL]])

    events, _ = await _first_turn(service, threads)

    interrupt = next(event for event in events if event.type == EVENT_INTERRUPT)
    assert set(interrupt.data) == {"prompt", "options", "expires_at"}
    blob = str(interrupt.data)
    assert "Chisa studies at Academy" not in blob
    assert "untrusted_tool_output" not in blob and "ledger" not in blob


async def test_reply_resumes_the_checkpoint_and_the_composer_sees_the_whole_ledger() -> None:
    script = [
        [_rag()],
        [ASK_CALL],
        [_call("search_lore", {"query": "dialogue"})],
        [_call("finish", {})],
    ]
    service, threads, composer, store, llm, telemetry = _stack(script)
    _, thread = await _first_turn(service, threads)

    events = await _events(service, _request(thread.id, "có"))

    assert events[0].data["lane"] == "agentic"
    assert EVENT_INTERRUPT not in [event.type for event in events]
    question, evidence, _ = composer.calls[0]
    assert question.startswith("Tacet Field là gì?") and question.endswith("có")
    assert [item.evidence_id for item in evidence] == ["advanced_rag:1", "search_lore:2"]
    assert store.saved == {}
    assert telemetry.interrupts == ["resumed"]
    assert threads.turns[-1].question == "có"


async def test_expired_interrupt_makes_the_reply_a_new_turn() -> None:
    service, threads, composer, store, llm, telemetry = _stack([[_rag()], [ASK_CALL], [_rag()]])
    _, thread = await _first_turn(service, threads)
    store.expire()

    await _events(service, _request(thread.id, "Tacet Field là gì nữa?"))

    assert telemetry.interrupts == []
    assert "<user_reply>" not in llm.prompts[2].user_message
    assert composer.calls[0][0] == "Tacet Field là gì nữa?"


async def test_changing_the_mode_cancels_the_pending_interrupt() -> None:
    service, threads, _, store, _, telemetry = _stack([[_rag()], [ASK_CALL]])
    _, thread = await _first_turn(service, threads)

    await service.cancel_interrupt(thread.id)

    assert store.saved == {}
    assert telemetry.interrupts == ["cancelled"]


@pytest.mark.parametrize("entitled", [True, False])
async def test_a_turn_outside_agentic_never_resumes_and_drops_the_interrupt(entitled) -> None:
    service, threads, composer, store, llm, telemetry = _stack([[_rag()], [ASK_CALL]])
    _, thread = await _first_turn(service, threads)
    calls_before = len(llm.prompts)
    later = _request(
        thread.id,
        "Tacet Field là gì nữa?",
        mode_override=ChatMode.ADVANCED if entitled else ChatMode.AGENTIC,
        can_use_agentic=entitled,
        is_guest=not entitled,
    )

    await _events(service, later)

    assert store.saved == {}
    assert telemetry.interrupts == ["cancelled"]
    assert len(llm.prompts) == calls_before


async def test_a_reply_that_meets_a_full_bulkhead_drops_the_interrupt() -> None:
    bulkhead = AgentBulkhead(1)
    service, threads, _, store, llm, telemetry = _stack(
        [[_rag()], [ASK_CALL]], bulkhead=bulkhead
    )
    _, thread = await _first_turn(service, threads)
    calls_before = len(llm.prompts)
    assert bulkhead.try_acquire()

    await _events(service, _request(thread.id, "Tacet Field là gì nữa?"))

    assert store.saved == {}
    assert telemetry.interrupts == ["cancelled"]
    assert len(llm.prompts) == calls_before


async def test_memory_evidence_is_not_persisted_in_the_checkpoint() -> None:
    async def recall(arguments: QueryArgs):
        return (_evidence("m:1", "Senpai likes tea.").model_copy(update={"kind": "memory"}),)

    async def lore(arguments: QueryArgs):
        return (_evidence("l:1"),)

    registry = ToolRegistry(
        (
            AgentTool("recall_memory", "1", "n", QueryArgs, 1.0, recall),
            AgentTool("advanced_rag", "1", "n", QueryArgs, 1.0, lore),
        )
    )
    script = [
        [_call("recall_memory", {"query": "tea"}), _rag()],
        [ASK_CALL],
    ]
    service, threads, _, store, _, _ = _stack(script, registry=registry)

    _, thread = await _first_turn(service, threads)

    saved = store.saved[thread.id][0]
    assert [entry.evidence_id for entry in saved.entries] == ["l:1"]


class FakeRedis:
    def __init__(self) -> None:
        self.data: dict[str, object] = {}
        self.ttls: dict[str, int | None] = {}

    async def set_json(self, key, value, ttl=None):
        self.data[key] = value
        self.ttls[key] = ttl

    async def get_json(self, key):
        return self.data.get(key)

    async def get_and_delete(self, key):
        value = self.data.pop(key, None)
        return None if value is None else json.dumps(value)

    async def remove(self, key):
        return self.data.pop(key, None) is not None


async def test_redis_store_round_trips_and_removes_the_checkpoint_on_take() -> None:
    runtime, _, limits = _runtime([[_rag()], [ASK_CALL]], link=lambda q: ("Nobody",))
    run = await runtime.run(QUESTION, limits.new_budget(), can_ask=True)
    redis, thread_id = FakeRedis(), uuid4()
    store = RedisAgentCheckpointStore(redis)

    await store.put(thread_id, run.checkpoint, TTL)

    assert list(redis.ttls.values()) == [TTL]
    assert await store.take(thread_id) == run.checkpoint
    assert redis.data == {} and await store.take(thread_id) is None


async def test_redis_store_drops_an_unreadable_snapshot_and_reports_discards() -> None:
    redis, thread_id = FakeRedis(), uuid4()
    store = RedisAgentCheckpointStore(redis)
    await redis.set_json(f"chat:v2:agent-checkpoint:{thread_id}", {"question": "old shape"})

    assert await store.take(thread_id) is None
    assert redis.data == {}
    assert await store.discard(thread_id) is False
    await redis.set_json(f"chat:v2:agent-checkpoint:{thread_id}", {})
    assert await store.discard(thread_id) is True


async def test_two_replies_cannot_both_take_the_same_checkpoint() -> None:
    runtime, _, limits = _runtime([[_rag()], [ASK_CALL]], link=lambda q: ("Nobody",))
    run = await runtime.run(QUESTION, limits.new_budget(), can_ask=True)
    redis, thread_id = FakeRedis(), uuid4()
    store = RedisAgentCheckpointStore(redis)
    await store.put(thread_id, run.checkpoint, TTL)

    taken = await asyncio.gather(store.take(thread_id), store.take(thread_id))

    assert sorted(item is None for item in taken) == [False, True]


async def test_a_restored_scratchpad_is_identical_to_the_live_one() -> None:
    steps = [
        [_call("advanced_rag", {"query": "Tacet Field"})],
        [_call("search_lore", {"query": "dialogue"})],
        [ASK_CALL],
    ]
    first, llm, limits = _runtime(steps, link=lambda q: ("Nobody",))
    asked = await first.run(QUESTION, limits.new_budget(), can_ask=True)
    live = llm.prompts[-1].user_message
    second, resumed_llm, _ = _runtime([[_call("finish", {})]], link=lambda q: ("Nobody",))

    await second.run("ok", limits.new_budget(), resume=asked.checkpoint, can_ask=True)

    restored = resumed_llm.prompts[0].user_message
    marker = "Steps so far:\n"
    assert 'arguments: {"query":"Tacet Field"}' in restored
    assert 'arguments: {"query":"dialogue"}' in restored
    assert restored.split(marker)[1].startswith(live.split(marker)[1])


async def test_redis_store_round_trips_the_tool_arguments() -> None:
    runtime, _, limits = _runtime(
        [[_call("advanced_rag", {"query": "Tacet Field"})], [ASK_CALL]],
        link=lambda q: ("Nobody",),
    )
    run = await runtime.run(QUESTION, limits.new_budget(), can_ask=True)
    store = RedisAgentCheckpointStore(FakeRedis())
    thread_id = uuid4()

    await store.put(thread_id, run.checkpoint, TTL)

    restored = await store.take(thread_id)
    assert restored.arguments == run.checkpoint.arguments != ()


async def test_a_checkpoint_saved_before_arguments_were_kept_still_restores() -> None:
    redis, thread_id = FakeRedis(), uuid4()
    runtime, _, limits = _runtime([[_rag()], [ASK_CALL]], link=lambda q: ("Nobody",))
    run = await runtime.run(QUESTION, limits.new_budget(), can_ask=True)
    store = RedisAgentCheckpointStore(redis)
    await store.put(thread_id, run.checkpoint, TTL)
    del redis.data[f"chat:v2:agent-checkpoint:{thread_id}"]["arguments"]

    restored = await store.take(thread_id)

    assert restored is not None and restored.arguments == ()
    second, llm, _ = _runtime([[_call("finish", {})]], link=lambda q: ("Nobody",))
    await second.run("ok", limits.new_budget(), resume=restored, can_ask=True)
    assert "arguments:" not in llm.prompts[0].user_message
