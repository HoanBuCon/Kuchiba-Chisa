"""The bounded agent loop of an Agentic turn: slot, progress, interrupts and metrics (MODE-006)."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncGenerator, Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from time import monotonic
from uuid import UUID

from app.application.agent_bulkhead import AgentBulkhead, BulkheadLease
from app.application.turns.answers import agent_web_source, bounded
from app.application.turns.contracts import TurnRequest
from app.application.turns.events import STATUS_INTERRUPTED
from app.domain.interfaces.agent_runtime import (
    AgentCheckpoint,
    AgentProgress,
    AgentRun,
    AgentStopReason,
    IAgentCheckpointStore,
    IAgentRuntime,
)
from app.domain.interfaces.llm_provider import LLMCallBudget
from app.domain.interfaces.observability import (
    BudgetKind,
    CounterSignal,
    HistogramSignal,
    IOperationalTelemetry,
    TelemetryDimensions,
    TraceOperation,
)
from app.domain.models.evidence import Evidence
from app.domain.models.thread import ChatMode, DowngradeReason, ModeDecision
from app.domain.services.agent_runtime.limits import AgentLimits
from app.domain.services.agent_tools.tool_context import TurnScope, bind_turn_scope
from app.domain.services.knowledge.composer import WEB_KIND, ComposedAnswer
from app.domain.services.knowledge.lane_router import Lane
from app.domain.services.knowledge.web_context import WebSource

_STOP_BUDGET_KIND = {
    AgentStopReason.BUDGET_LLM_CALLS: BudgetKind.CALLS,
    AgentStopReason.BUDGET_TOOL_CALLS: BudgetKind.CALLS,
    AgentStopReason.BUDGET_TIME: BudgetKind.TIME,
    AgentStopReason.BUDGET_TOKENS: BudgetKind.TOKENS,
    AgentStopReason.BUDGET_COST: BudgetKind.COST,
}
log = logging.getLogger(__name__)
# Asking the user back is a planned end of the loop, not a degradation.
_CLEAN_STOPS = frozenset(
    {AgentStopReason.SUFFICIENT, AgentStopReason.FINISHED, AgentStopReason.INTERRUPTED}
)
OUTCOME_RESUMED = "resumed"
OUTCOME_CANCELLED = "cancelled"
DEFAULT_INTERRUPT_TTL_SECONDS = 600
MEMORY_KIND = "memory"
# Personal and web text reach the Composer as context, never as lore, so neither is checkpointed.
CONTEXT_KINDS = frozenset({MEMORY_KIND, WEB_KIND})


def _agent_span_status(reason: AgentStopReason) -> str:
    """Planner failure is an error and other unclean stops degraded, so tail sampling keeps them."""
    if reason is AgentStopReason.PLANNER_FAILED:
        return "error"
    return "ok" if reason in _CLEAN_STOPS else "degraded"


@dataclass(frozen=True)
class AgentEvidence:
    """What the loop gathered, split by how the Composer may use it."""

    lore: tuple[Evidence, ...]
    recalled: tuple[str, ...]
    web: tuple[str, ...]
    web_sources: tuple[WebSource, ...]


def split_evidence(items: tuple[Evidence, ...]) -> AgentEvidence:
    found_web = tuple(item for item in items if item.kind == WEB_KIND)
    return AgentEvidence(
        lore=tuple(item for item in items if item.kind not in CONTEXT_KINDS),
        recalled=tuple(item.text for item in items if item.kind == MEMORY_KIND),
        web=tuple(item.text for item in found_web),
        web_sources=tuple(agent_web_source(item) for item in found_web),
    )


class AgenticLane:
    def __init__(
        self,
        agent: IAgentRuntime | None,
        limits: AgentLimits,
        bulkhead: AgentBulkhead | None,
        checkpoints: IAgentCheckpointStore | None,
        interrupt_ttl_seconds: int,
        telemetry: IOperationalTelemetry,
    ) -> None:
        self._agent = agent
        self._limits = limits
        self._bulkhead = bulkhead
        self._checkpoints = checkpoints
        self._interrupt_ttl = interrupt_ttl_seconds
        self._telemetry = telemetry

    def runs(self, decision: ModeDecision) -> bool:
        return self._agent is not None and decision.effective is ChatMode.AGENTIC

    def new_budget(self) -> LLMCallBudget:
        return self._limits.new_budget()

    async def enter_bulkhead(
        self, decision: ModeDecision
    ) -> tuple[ModeDecision, BulkheadLease | None]:
        """An Agentic turn takes a slot of its own or runs as Advanced, never a shared one."""
        if self._bulkhead is None or not self.runs(decision):
            return decision, None
        lease = await self._bulkhead.acquire()
        if lease is not None:
            return decision, lease
        busy = replace(
            decision, effective=ChatMode.ADVANCED, downgrade_reason=DowngradeReason.AGENTIC_BUSY
        )
        return busy, None

    async def release(self, lease: BulkheadLease | None) -> None:
        if lease is not None and self._bulkhead is not None:
            await self._bulkhead.release_lease(lease)

    async def run(
        self,
        request: TurnRequest,
        budget: LLMCallBudget,
        resume: AgentCheckpoint | None,
    ) -> AsyncGenerator[AgentProgress | AgentRun, None]:
        """Yields each step while the loop runs, then its finished run."""
        if self._agent is None:
            raise RuntimeError("the Agentic lane needs an agent runtime")
        started = monotonic()
        progress: asyncio.Queue[AgentProgress | None] = asyncio.Queue()
        # The task copies the context here, so tools see the owner, never a planner argument.
        scope = TurnScope(request.owner, request.is_guest)
        with bind_turn_scope(scope):
            task = asyncio.create_task(
                self._traced_agent_run(
                    self._agent,
                    request.message,
                    budget,
                    progress.put_nowait,
                    resume=resume,
                    can_ask=self._checkpoints is not None,
                )
            )
        # The sentinel ends the stream whether the loop finished or failed.
        task.add_done_callback(lambda _: progress.put_nowait(None))
        try:
            while (step := await progress.get()) is not None:
                yield step
            run = task.result()
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        self._record_agent_metrics(run, monotonic() - started)
        yield run

    async def _traced_agent_run(
        self,
        agent: IAgentRuntime,
        message: str,
        budget: LLMCallBudget,
        progress: Callable[[AgentProgress], None],
        *,
        resume: AgentCheckpoint | None,
        can_ask: bool,
    ) -> AgentRun:
        # Opened inside the task so child spans nest under it, and never held across a yield.
        dimensions = TelemetryDimensions(mode="agentic", lane=Lane.AGENTIC.value)
        with self._telemetry.span(TraceOperation.INVOKE_AGENT, dimensions) as span:
            run = await agent.run(message, budget, progress, resume=resume, can_ask=can_ask)
            span.set_dimensions(TelemetryDimensions(outcome=run.stop_reason.value))
            span.set_status(_agent_span_status(run.stop_reason))
            return run

    async def pending_interrupt(self, thread_id: UUID) -> AgentCheckpoint | None:
        if self._checkpoints is None:
            return None
        checkpoint = await self._checkpoints.take(thread_id)
        if checkpoint is not None:
            self._count_interrupt(OUTCOME_RESUMED)
        return checkpoint

    async def try_interrupt(
        self, request: TurnRequest, thread_id: UUID, run: AgentRun
    ) -> tuple[ComposedAnswer, datetime] | None:
        """The question to show and its expiry, or None when the loop has to answer instead."""
        checkpoint = run.checkpoint
        if self._checkpoints is None or checkpoint is None:
            return None
        asked = ComposedAnswer(checkpoint.ask, abstained=False, status=STATUS_INTERRUPTED)
        asked = bounded(request.message, asked)
        # A question the boundaries rewrote is not one to wait on.
        if asked.status != STATUS_INTERRUPTED:
            return None
        # Memory and web text are context for the Composer only, so they never rest in the store.
        lore_only = tuple(e for e in checkpoint.entries if e.evidence.kind not in CONTEXT_KINDS)
        try:
            await self._checkpoints.put(
                thread_id, replace(checkpoint, entries=lore_only), self._interrupt_ttl
            )
        except Exception:  # noqa: BLE001 - a lost checkpoint degrades to a plain answer
            log.warning("agent checkpoint could not be saved; answering instead")
            return None
        return asked, datetime.now(UTC) + timedelta(seconds=self._interrupt_ttl)

    async def cancel_interrupt(self, thread_id: UUID) -> None:
        """A mode change or a non-Agentic turn drops the question that was waiting (MODE-005)."""
        if self._checkpoints is not None and await self._checkpoints.discard(thread_id):
            self._count_interrupt(OUTCOME_CANCELLED)

    def _count_interrupt(self, outcome: str) -> None:
        self._telemetry.count(CounterSignal.AGENT_INTERRUPTS, TelemetryDimensions(outcome=outcome))

    def _record_agent_metrics(self, run: AgentRun, seconds: float) -> None:
        """Counts only bounded labels: the stop reason is an enum, never user text (MODE-006)."""
        outcome = TelemetryDimensions(outcome=run.stop_reason.value)
        self._telemetry.count(CounterSignal.AGENT_TURNS, outcome)
        self._telemetry.count(CounterSignal.AGENT_PLANNER_CALLS, outcome, run.planner_calls)
        self._telemetry.count(CounterSignal.AGENT_TOOL_CALLS, outcome, run.tool_calls)
        if run.forced_finish:
            self._telemetry.count(CounterSignal.AGENT_FORCED_FINISH, outcome)
        self._telemetry.observe(HistogramSignal.AGENT_TURN_DURATION, seconds, outcome)

    def degradation(self, run: AgentRun) -> tuple[str, ...]:
        """A turn that stopped for any reason but an answer-ready one says why (AGT-006)."""
        if run.stop_reason.budget_exhausted:
            self._telemetry.count(
                CounterSignal.LLM_BUDGET_EXHAUSTED,
                TelemetryDimensions(
                    purpose="agent_planner",
                    outcome=run.stop_reason.value,
                    lane=Lane.AGENTIC.value,
                    kind=_STOP_BUDGET_KIND[run.stop_reason].value,
                ),
            )
        if run.stop_reason in _CLEAN_STOPS:
            return ()
        return (f"agent_{run.stop_reason.value}",)
