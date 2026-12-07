"""Agentic cost cap, progress events, bulkhead and metrics (COST-002, AGT-009/012, MODE-006)."""

import asyncio
import json

import pytest

from app.application.agent_bulkhead import AgentBulkhead
from app.application.chat_turns import (
    EVENT_COMPLETED,
    EVENT_EVIDENCE,
    EVENT_STARTED,
    EVENT_STEP,
    AdvancedTurnService,
)
from app.domain.interfaces.agent_runtime import AgentRun, AgentStopReason
from app.domain.interfaces.observability import (
    CounterSignal,
    GaugeSignal,
    HistogramSignal,
    NoopOperationalTelemetry,
)
from app.domain.models.thread import ChatMode
from app.domain.services.agent_runtime.limits import AgentLimits
from app.domain.services.chisa_voice import (
    AGENT_PLANNING_LABEL,
    AGENT_TOOL_LABELS,
    AGENTIC_BUSY_NOTICE,
)
from app.domain.services.token_cost import TokenPrices
from tests.unit.agent_tools.test_agent_runtime import (
    _call,
    _events,
    _rag,
    _registry,
    _request,
    _run,
    _runtime,
)
from tests.unit.test_chat_turns import Composer, Flow, Threads

# One call of 4000 input tokens costs $4 at this price, which keeps the arithmetic obvious.
PRICEY = TokenPrices(input_per_million=1_000.0)
CALL_TOKENS = 4_000
AGENTIC = {"mode_override": ChatMode.AGENTIC, "can_use_agentic": True}


class RecordingTelemetry:
    def __init__(self) -> None:
        self.counts: list = []
        self.observed: list = []
        self.gauges: list = []

    def span(self, operation, dimensions):
        return NoopOperationalTelemetry().span(operation, dimensions)

    def count(self, signal, dimensions, amount=1):
        self.counts.append((signal, dimensions.outcome, amount))

    def observe(self, signal, value_seconds, dimensions):
        self.observed.append((signal, dimensions.outcome))

    def set_gauge(self, signal, value, dimensions):
        self.gauges.append((signal, value))


async def test_cost_cap_stops_the_planner_before_the_next_call_would_pass_it() -> None:
    limits = AgentLimits(max_cost_usd=10.0, prices=PRICEY)
    runtime, llm, _ = _runtime(
        [[_rag("a")]], link=lambda q: ("Nobody",), limits=limits, tokens=CALL_TOKENS
    )

    run = await _run(runtime, limits)

    # $4 after one call allows a second ($8 projected); $8 after two projects $12, over the cap.
    assert run.stop_reason is AgentStopReason.BUDGET_COST
    assert run.stop_reason.budget_exhausted
    assert run.planner_calls == 2
    assert len(run.evidence) == 2


async def test_zero_prices_never_trip_the_cost_cap() -> None:
    limits = AgentLimits(max_cost_usd=0.000001, max_llm_calls=3)
    runtime, llm, _ = _runtime(
        [[_rag("a")]], link=lambda q: ("Nobody",), limits=limits, tokens=CALL_TOKENS
    )

    run = await _run(runtime, limits)

    assert run.stop_reason is AgentStopReason.BUDGET_LLM_CALLS


def test_cost_cap_must_be_positive() -> None:
    with pytest.raises(ValueError):
        AgentLimits(max_cost_usd=0)


async def test_cost_stop_still_reaches_the_composer_and_is_recorded() -> None:
    limits = AgentLimits(max_cost_usd=10.0, prices=PRICEY)
    runtime, llm, _ = _runtime(
        [[_rag("a")]], link=lambda q: ("Nobody",), limits=limits, tokens=CALL_TOKENS
    )
    threads, composer = Threads(), Composer()
    service = AdvancedTurnService(threads, Flow(), composer, agent=runtime, agent_limits=limits)

    await _events(service, _request(**AGENTIC))

    assert len(composer.calls[0][1]) == 2
    assert threads.turns[0].degraded == ("agent_budget_cost",)


async def test_progress_events_carry_fixed_labels_and_nothing_from_the_prompt() -> None:
    registry, _ = _registry()
    runtime, llm, limits = _runtime([[_rag("ARGUMENT-CANARY")]], registry=registry)
    service = AdvancedTurnService(Threads(), Flow(), Composer(), agent=runtime, agent_limits=limits)

    events = await _events(service, _request(message="Tacet Field là gì? PROMPT-CANARY", **AGENTIC))

    steps = [event for event in events if event.type == EVENT_STEP]
    assert [(e.data["tool"], e.data["status"]) for e in steps] == [
        ("plan", "running"),
        ("advanced_rag", "running"),
        ("advanced_rag", "done"),
    ]
    assert steps[0].data["message"] == AGENT_PLANNING_LABEL
    assert steps[1].data["message"] == AGENT_TOOL_LABELS["advanced_rag"]
    assert all(set(event.data) == {"step", "tool", "status", "message"} for event in steps)
    serialized = json.dumps([event.data for event in steps], ensure_ascii=False)
    assert "ARGUMENT-CANARY" not in serialized and "PROMPT-CANARY" not in serialized
    types = [event.type for event in events]
    assert types[0] == EVENT_STARTED
    assert types.index(EVENT_STEP) < types.index(EVENT_EVIDENCE) < types.index(EVENT_COMPLETED)


async def test_advanced_turns_emit_no_progress_events() -> None:
    service = AdvancedTurnService(Threads(), Flow(), Composer())

    events = await _events(service, _request())

    assert EVENT_STEP not in [event.type for event in events]


class _GatedRuntime:
    """Holds an Agentic turn open until released, so a second one meets a full bulkhead."""

    def __init__(self) -> None:
        self.entered = asyncio.Event()
        self.release = asyncio.Event()
        self.runs = 0

    async def run(self, question, budget, progress=None, **options):
        self.runs += 1
        self.entered.set()
        await self.release.wait()
        return AgentRun((), AgentStopReason.NO_ACTION, 0, 0)


async def test_full_bulkhead_sends_the_turn_to_advanced_with_a_notice() -> None:
    gated = _GatedRuntime()
    telemetry = RecordingTelemetry()
    service = AdvancedTurnService(
        Threads(), Flow(), Composer(), agent=gated,
        agent_bulkhead=AgentBulkhead(1, telemetry), telemetry=telemetry,
    )
    first = asyncio.create_task(_events(service, _request(**AGENTIC)))
    await asyncio.wait_for(gated.entered.wait(), 1)

    second = await _events(service, _request(**AGENTIC))

    started = second[0].data
    assert started["mode_effective"] == "advanced"
    assert started["lane"] == "advanced"
    assert started["downgrade_reason"] == "agentic_busy"
    assert started["notice"] == AGENTIC_BUSY_NOTICE
    assert gated.runs == 1
    assert (CounterSignal.AGENT_BULKHEAD_REJECTIONS, None, 1) in telemetry.counts
    gated.release.set()
    await first


async def test_slot_is_released_when_the_turn_ends() -> None:
    bulkhead = AgentBulkhead(1)
    runtime, llm, limits = _runtime([[_rag()]])
    service = AdvancedTurnService(
        Threads(), Flow(), Composer(), agent=runtime, agent_limits=limits, agent_bulkhead=bulkhead
    )

    for _ in range(2):
        events = await _events(service, _request(**AGENTIC))
        assert events[0].data["mode_effective"] == "agentic"

    assert bulkhead.try_acquire()


async def test_advanced_turns_never_touch_the_bulkhead() -> None:
    bulkhead = AgentBulkhead(1)
    assert bulkhead.try_acquire()
    service = AdvancedTurnService(Threads(), Flow(), Composer(), agent_bulkhead=bulkhead)

    events = await _events(service, _request())

    assert events[0].data["downgrade_reason"] is None


def test_bulkhead_counts_slots_and_publishes_the_gauge() -> None:
    telemetry = RecordingTelemetry()
    bulkhead = AgentBulkhead(2, telemetry)

    assert [bulkhead.try_acquire() for _ in range(3)] == [True, True, False]
    bulkhead.release()

    assert [value for _, value in telemetry.gauges] == [1, 2, 1]
    assert all(signal is GaugeSignal.AGENT_BULKHEAD_IN_USE for signal, _ in telemetry.gauges)
    with pytest.raises(ValueError):
        AgentBulkhead(0)


async def test_agent_metrics_use_the_stop_reason_as_their_only_label() -> None:
    limits = AgentLimits(max_llm_calls=3)
    runtime, llm, _ = _runtime(
        [[_rag("a")], [_call("search_lore", {"query": "b"})]],
        link=lambda q: ("Nobody",),
        limits=limits,
    )
    telemetry = RecordingTelemetry()
    service = AdvancedTurnService(
        Threads(), Flow(), Composer(), agent=runtime, agent_limits=limits, telemetry=telemetry
    )

    await _events(service, _request(**AGENTIC))

    reason = AgentStopReason.BUDGET_LLM_CALLS.value
    assert (CounterSignal.AGENT_TURNS, reason, 1) in telemetry.counts
    assert (CounterSignal.AGENT_PLANNER_CALLS, reason, 2) in telemetry.counts
    assert (CounterSignal.AGENT_TOOL_CALLS, reason, 2) in telemetry.counts
    assert (HistogramSignal.AGENT_TURN_DURATION, reason) in telemetry.observed


async def test_forced_finish_is_counted_when_the_last_planner_call_could_only_finish() -> None:
    limits = AgentLimits(max_llm_calls=3)
    runtime, llm, _ = _runtime(
        [[_rag("a")], [_call("finish", {})]], link=lambda q: ("Nobody",), limits=limits
    )
    telemetry = RecordingTelemetry()
    service = AdvancedTurnService(
        Threads(), Flow(), Composer(), agent=runtime, agent_limits=limits, telemetry=telemetry
    )

    await _events(service, _request(**AGENTIC))

    forced = (CounterSignal.AGENT_FORCED_FINISH, AgentStopReason.FINISHED.value, 1)
    assert forced in telemetry.counts
