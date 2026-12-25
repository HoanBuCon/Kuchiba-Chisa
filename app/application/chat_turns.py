"""One v2 chat turn as typed events: mode, retrieval, Composer, persistence (ADV-001, ADV-009)."""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import AsyncGenerator, AsyncIterator, Callable, Mapping
from contextlib import aclosing
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from time import monotonic
from typing import Any
from uuid import UUID, uuid4

import structlog

from app.application.agent_bulkhead import AgentBulkhead, BulkheadLease
from app.application.entity_images import EntityImageService
from app.application.turn_appraisal import TurnAppraisal, TurnLabelling
from app.application.turn_steps import (
    COMPOSE,
    UNDERSTAND,
    VERIFY,
    AdvancedSteps,
)
from app.application.turns.answers import (
    ENTITY_COLLECTION,
    EntityIllustrator,
    agent_web_source,
    bounded,
    with_web_sources,
)
from app.application.turns.composing import TurnComposer
from app.application.turns.contracts import (
    IAnswerComposer,
    IEvidenceFlow,
    ReplyReference,
    ThreadBusyError,
    ThreadNotFoundError,
    TurnEvent,
    TurnRequest,
)
from app.application.turns.conversation import Conversation
from app.application.turns.events import (
    EVENT_COMPLETED,
    EVENT_EVIDENCE,
    EVENT_FAILED,
    EVENT_INTERRUPT,
    EVENT_STARTED,
    EVENT_STEP,
    EVENT_TOKEN,
    STATUS_BOUNDARY_REFUSED,
    STATUS_INPUT_BLOCKED,
    STATUS_INTERRUPTED,
    STATUS_MEMORY_CONSENT_REQUIRED,
    TurnStream,
    advanced_step,
    annotate_turn,
    evidence_events,
    started_event,
    step_event,
)
from app.application.turns.gathering import EvidenceGatherer, Gathered
from app.application.turns.history import chat_history, exchanges
from app.application.turns.planning import TurnPlanner
from app.application.turns.preparation import TurnPreparer
from app.domain.entities.emotion import EmotionState
from app.domain.ingestion.entity_linking import EntityLinker
from app.domain.interfaces.agent_runtime import (
    AgentCheckpoint,
    AgentProgress,
    AgentRun,
    AgentStopReason,
    IAgentCheckpointStore,
    IAgentRuntime,
)
from app.domain.interfaces.community_context import ICommunityContext
from app.domain.interfaces.explicit_memory import IExplicitMemoryWriter
from app.domain.interfaces.image_describer import IImageDescriber
from app.domain.interfaces.llm_provider import LLMCallBudget
from app.domain.interfaces.observability import (
    BudgetKind,
    CounterSignal,
    HistogramSignal,
    IOperationalTelemetry,
    NoopOperationalTelemetry,
    TelemetryDimensions,
    TraceOperation,
)
from app.domain.interfaces.personal_context import IPersonalContext, PersonalContext
from app.domain.interfaces.threads import (
    IThreadStore,
    IThreadSummaryStore,
    ITurnCommit,
    ITurnLock,
)
from app.domain.models.thread import (
    ChatMode,
    DowngradeReason,
    ModeDecision,
    Thread,
    TurnRecord,
    resolve_mode,
)
from app.domain.observability.steps import StepKind, register_step
from app.domain.services.agent_runtime.limits import AgentLimits
from app.domain.services.agent_tools.tool_context import TurnScope, bind_turn_scope
from app.domain.services.community.ambient_manager import (
    AmbientMoodManager,
)
from app.domain.services.community.context_block import CommunityContextBuilder
from app.domain.services.conversation_window import (
    UNCOVERED_FETCH_LIMIT,
    TokenCounter,
    require_trigger_below_budget,
    summary_due,
    turn_tokens,
    window_turns,
)
from app.domain.services.guardrails.injection_guard import (
    InjectionGuard,
)
from app.domain.services.guardrails.pii_redaction import PiiRedactor
from app.domain.services.knowledge.advanced_retrieval import AdvancedEvidence
from app.domain.services.knowledge.composer import (
    CONVERSATIONAL_STATUSES,
    WEB_KIND,
    ComposedAnswer,
)
from app.domain.services.knowledge.context_packer import ContextPacker
from app.domain.services.knowledge.lane_router import Lane, choose_lane
from app.domain.services.knowledge.turn_budget import (
    new_advanced_budget,
)
from app.domain.services.knowledge.understanding import (
    IQuestionUnderstander,
)
from app.domain.services.knowledge.web_context import (
    WebContext,
)
from app.domain.services.state_manager import StateManager
from app.domain.services.token_cost import TokenPrices, estimate_cost_usd
from app.shared.utils.token_estimator import TokenEstimator

__all__ = [
    "ENTITY_COLLECTION",
    "EVENT_COMPLETED",
    "EVENT_EVIDENCE",
    "EVENT_FAILED",
    "EVENT_INTERRUPT",
    "EVENT_STARTED",
    "EVENT_STEP",
    "EVENT_TOKEN",
    "STATUS_BOUNDARY_REFUSED",
    "STATUS_INPUT_BLOCKED",
    "STATUS_INTERRUPTED",
    "STATUS_MEMORY_CONSENT_REQUIRED",
    "AdvancedTurnService",
    "IAnswerComposer",
    "IEvidenceFlow",
    "ReplyReference",
    "ThreadBusyError",
    "ThreadNotFoundError",
    "TurnEvent",
    "TurnRequest",
]

PREPARE_STEP = register_step("prepare", StepKind.PREPARE)
LOAD_CONVERSATION_STEP = register_step("load_conversation", StepKind.PREPARE)
LOAD_PERSONAL_STEP = register_step("load_personal", StepKind.RETRIEVE)
UNDERSTAND_STEP = register_step("understand", StepKind.ROUTE)
PERSIST_STEP = register_step("persist", StepKind.PERSIST)
# Token streaming crosses yields, so only the emotion read before completion is a span.
LOAD_EMOTION_STEP = register_step("load_emotion", StepKind.DELIVER)
ADVANCED_DEADLINE_SECONDS = 30.0
HISTORY_TOKEN_BUDGET = 1_500
SUMMARY_TRIGGER_TOKENS = 1_200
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
# Keeps the whitespace, so the deltas of a turn join back into its exact text.
_SENTENCE = re.compile(r"(?<=[.!?]\s)")


def _agent_span_status(reason: AgentStopReason) -> str:
    """Planner failure is an error and other unclean stops degraded, so tail sampling keeps them."""
    if reason is AgentStopReason.PLANNER_FAILED:
        return "error"
    return "ok" if reason in _CLEAN_STOPS else "degraded"


def _worth_remembering(request: TurnRequest, record: TurnRecord) -> bool:
    """Guests have no long-term memory, and only conversation carries facts about the person."""
    return not request.is_guest and record.lane == Lane.COMPANION.value


MEMORY_KIND = "memory"
# Personal and web text reach the Composer as context, never as lore, so neither is checkpointed.
CONTEXT_KINDS = frozenset({MEMORY_KIND, WEB_KIND})


class AdvancedTurnService:
    """Decides the mode; Agentic runs only when an agent runtime is wired, else it is Advanced."""

    def __init__(
        self,
        threads: IThreadStore,
        flow: IEvidenceFlow,
        composer: IAnswerComposer,
        *,
        injection_guard: InjectionGuard | None = None,
        pii: PiiRedactor | None = None,
        personal: IPersonalContext | None = None,
        linker: EntityLinker | None = None,
        images: EntityImageService | None = None,
        understander: IQuestionUnderstander | None = None,
        commit: ITurnCommit | None = None,
        lock: ITurnLock | None = None,
        summaries: IThreadSummaryStore | None = None,
        history_token_budget: int = HISTORY_TOKEN_BUDGET,
        summary_trigger_tokens: int = SUMMARY_TRIGGER_TOKENS,
        count_tokens: TokenCounter = TokenEstimator.estimate,
        prices: TokenPrices | None = None,
        telemetry: IOperationalTelemetry | None = None,
        agent: IAgentRuntime | None = None,
        agent_limits: AgentLimits | None = None,
        agent_bulkhead: AgentBulkhead | None = None,
        agent_checkpoints: IAgentCheckpointStore | None = None,
        interrupt_ttl_seconds: int = DEFAULT_INTERRUPT_TTL_SECONDS,
        explicit_memory: IExplicitMemoryWriter | None = None,
        image_describer: IImageDescriber | None = None,
        community_context: ICommunityContext | None = None,
        community_builder: CommunityContextBuilder | None = None,
        context_packer: ContextPacker | None = None,
        corrective: bool = False,
        web: WebContext | None = None,
        citations_v2: bool = False,
        ambient_blend_weights: Mapping[str, float] | None = None,
        ambient_stimulus_gain: float = 1.0,
        appraisal: TurnAppraisal | None = None,
    ) -> None:
        self._appraisal = appraisal
        self._ambient_stimulus_gain = ambient_stimulus_gain
        self._community = community_context
        self._agent = agent
        self._agent_limits = agent_limits or AgentLimits()
        self._bulkhead = agent_bulkhead
        self._checkpoints = agent_checkpoints
        self._interrupt_ttl = interrupt_ttl_seconds
        self._threads = threads
        self._personal = personal
        self._linker = linker
        self._commit = commit
        self._lock = lock
        if summaries is not None:
            require_trigger_below_budget(history_token_budget, summary_trigger_tokens)
        self._summaries = summaries
        self._history_budget = history_token_budget
        self._summary_trigger = summary_trigger_tokens
        self._count_tokens: Callable[[str], int] = count_tokens
        self._prices = prices or TokenPrices()
        self._telemetry = telemetry or NoopOperationalTelemetry()
        self._planner = TurnPlanner(linker, understander, self._telemetry)
        self._gatherer = EvidenceGatherer(flow, web, corrective, self._telemetry)
        self._preparer = TurnPreparer(
            injection_guard or InjectionGuard(),
            pii or PiiRedactor(),
            explicit_memory,
            image_describer,
        )
        self._composing = TurnComposer(
            composer,
            context_packer,
            community_context,
            community_builder or CommunityContextBuilder(),
            ambient_blend_weights,
            self._telemetry,
        )
        self._illustrator = EntityIllustrator(images, citations_v2)
        self._citations_v2 = citations_v2

    async def run(self, request: TurnRequest) -> AsyncIterator[TurnEvent]:
        """Runs the turn in its own task, which holds the `chat.turn` span as current."""
        # A span attached across a `yield` detaches in whichever context resumes the generator.
        stream = TurnStream()
        task = asyncio.create_task(self._traced_turn(request, stream))
        task.add_done_callback(lambda _: stream.close())
        try:
            async for event in stream.drain():
                yield event
            task.result()
        finally:
            task.cancel()
            # Awaited so the span ends and the lock is released before the client is gone.
            await asyncio.gather(task, return_exceptions=True)

    async def _traced_turn(self, request: TurnRequest, stream: TurnStream) -> None:
        structlog.contextvars.bind_contextvars(turn_id=str(request.turn_id))
        with self._telemetry.span(TraceOperation.CHAT_TURN, TelemetryDimensions()) as span:
            span.set_turn(request.turn_id)
            try:
                async with aclosing(self._turn_events(request)) as events:
                    async for event in events:
                        annotate_turn(span, event)
                        await stream.emit(event)
            except asyncio.CancelledError:
                span.set_status("cancelled", "client_cancelled")
                raise

    async def _turn_events(self, request: TurnRequest) -> AsyncGenerator[TurnEvent, None]:
        thread = await self._thread(request)
        token = await self._lock.acquire(thread.id) if self._lock else None
        if self._lock and token is None:
            raise ThreadBusyError(str(thread.id))
        try:
            async for event in self._run_locked(request, thread):
                yield event
        finally:
            if self._lock and token:
                await self._lock.release(thread.id, token)

    async def _run_locked(self, request: TurnRequest, thread: Thread) -> AsyncIterator[TurnEvent]:
        existing = await self._threads.find_turn(thread.id, request.turn_id)
        if existing is not None:
            # A retried request must not spend LLM calls or store the exchange twice.
            yield await self._completed(request.owner, existing, replayed=True)
            return
        decision = resolve_mode(
            override=request.mode_override,
            thread_mode=thread.mode,
            account_default=None,
            can_use_agentic=request.can_use_agentic,
            channel_ceiling=request.channel_ceiling,
        )
        decision, lease = await self._enter_bulkhead(decision)
        # A reply that cannot reach the loop (MODE-005, full bulkhead) must not resume a later one.
        if not self._runs_agent(decision):
            await self.cancel_interrupt(thread.id)
        try:
            async for event in self._run_decided(request, thread, decision):
                yield event
        finally:
            if lease is not None and self._bulkhead is not None:
                await self._bulkhead.release_lease(lease)

    async def cancel_interrupt(self, thread_id: UUID) -> None:
        """A mode change or a non-Agentic turn drops the question that was waiting (MODE-005)."""
        if self._checkpoints is not None and await self._checkpoints.discard(thread_id):
            self._count_interrupt(OUTCOME_CANCELLED)

    def _count_interrupt(self, outcome: str) -> None:
        self._telemetry.count(CounterSignal.AGENT_INTERRUPTS, TelemetryDimensions(outcome=outcome))

    async def _enter_bulkhead(
        self, decision: ModeDecision
    ) -> tuple[ModeDecision, BulkheadLease | None]:
        """An Agentic turn takes a slot of its own or runs as Advanced, never a shared one."""
        if self._bulkhead is None or not self._runs_agent(decision):
            return decision, None
        lease = await self._bulkhead.acquire()
        if lease is not None:
            return decision, lease
        busy = replace(
            decision, effective=ChatMode.ADVANCED, downgrade_reason=DowngradeReason.AGENTIC_BUSY
        )
        return busy, None

    async def _run_decided(
        self, request: TurnRequest, thread: Thread, decision: ModeDecision
    ) -> AsyncIterator[TurnEvent]:
        budget = self._new_budget(decision)
        with self._telemetry.step(PREPARE_STEP):
            request, refusal = await self._preparer.prepare(request, thread, budget)
        if refusal is not None:
            async for event in self._refuse(request, thread, decision, budget, refusal):
                yield event
            return
        with self._telemetry.step(LOAD_CONVERSATION_STEP):
            conversation = await self._conversation(thread.id)
        labelling = self._begin_labelling(request, conversation, budget)
        conversation = replace(conversation, labelling=labelling)
        # Understanding and retrieval do not need the person's context, so it loads beside them.
        personal = asyncio.create_task(self._personal_context(request, labelling))
        try:
            async for event in self._answer(
                request, thread, decision, budget, conversation, personal
            ):
                yield event
        finally:
            personal.cancel()
            if labelling is not None:
                labelling.cancel()
            # Awaited so a failure in the losing branch is consumed, not left unretrieved.
            await asyncio.gather(personal, return_exceptions=True)

    def _begin_labelling(
        self, request: TurnRequest, conversation: Conversation, budget: LLMCallBudget
    ) -> TurnLabelling | None:
        if self._appraisal is None or self._personal is None:
            return None
        history = chat_history(exchanges(conversation.history))
        return self._appraisal.begin(request.message, history, budget)

    async def _refuse(
        self,
        request: TurnRequest,
        thread: Thread,
        decision: ModeDecision,
        budget: LLMCallBudget,
        answer: ComposedAnswer,
    ) -> AsyncIterator[TurnEvent]:
        yield started_event(request, thread, decision, Lane.ADVANCED)
        record = self._record(request, thread, decision, answer, (), budget, Lane.ADVANCED)
        with self._telemetry.step(PERSIST_STEP):
            await self._threads.save_turn(record)
        yield await self._completed(request.owner, record, replayed=False)

    def _runs_agent(self, decision: ModeDecision) -> bool:
        return self._agent is not None and decision.effective is ChatMode.AGENTIC

    def _new_budget(self, decision: ModeDecision) -> LLMCallBudget:
        if self._runs_agent(decision):
            return self._agent_limits.new_budget()
        return new_advanced_budget(ADVANCED_DEADLINE_SECONDS)

    async def _answer(
        self,
        request: TurnRequest,
        thread: Thread,
        decision: ModeDecision,
        budget: LLMCallBudget,
        conversation: Conversation,
        personal: asyncio.Task[PersonalContext],
    ) -> AsyncIterator[TurnEvent]:
        if self._runs_agent(decision):
            async for event in self._answer_agentic(
                request, thread, decision, budget, conversation, personal
            ):
                yield event
            return
        steps = AdvancedSteps()
        planning_started = monotonic()
        with self._telemetry.step(UNDERSTAND_STEP):
            plan = await self._planner.plan(request, conversation.history, budget)
        planning_seconds = monotonic() - planning_started
        yield started_event(request, thread, decision, plan.lane)
        if plan.lane is Lane.COMPANION:
            async for event in self._companion_turn(
                request, thread, decision, budget, conversation, personal
            ):
                yield event
            return
        yield advanced_step(steps.done_after(UNDERSTAND, planning_seconds))
        gathered: Gathered | None = None
        async for item in self._gatherer.gather(request, plan, budget, steps):
            if isinstance(item, Gathered):
                gathered = item
            else:
                yield item
        if gathered is None:
            raise RuntimeError("gathering ended without its result")
        found, web = gathered.found, gathered.web
        degraded = (*plan.degraded, *found.degraded, *web.degraded)
        for event in evidence_events(found.evidence):
            yield event
        yield advanced_step(steps.started(COMPOSE))
        composed = await self._composing.compose(
            request,
            conversation,
            found,
            personal,
            budget,
            web=web.texts,
            web_sources=web.sources,
        )
        answer = with_web_sources(
            bounded(request.message, composed), web.sources, structured=self._citations_v2
        )
        answer = self._illustrator.with_citation_images(answer, found)
        yield advanced_step(steps.done(VERIFY))
        record = self._record(request, thread, decision, answer, degraded, budget, Lane.ADVANCED)
        image = self._illustrator.entity_image(found, answer)
        async for event in self._deliver(request, record, answer, conversation, budget, image):
            yield event

    async def _companion_turn(
        self,
        request: TurnRequest,
        thread: Thread,
        decision: ModeDecision,
        budget: LLMCallBudget,
        conversation: Conversation,
        personal: asyncio.Task[PersonalContext],
    ) -> AsyncIterator[TurnEvent]:
        companion = await self._composing.companion(request, conversation, personal, budget)
        answer = bounded(request.message, companion)
        record = self._record(request, thread, decision, answer, (), budget, Lane.COMPANION)
        async for event in self._deliver(request, record, answer, conversation, budget):
            yield event

    async def _answer_agentic(
        self,
        request: TurnRequest,
        thread: Thread,
        decision: ModeDecision,
        budget: LLMCallBudget,
        conversation: Conversation,
        personal: asyncio.Task[PersonalContext],
    ) -> AsyncIterator[TurnEvent]:
        assert self._agent is not None
        resume = await self._pending_interrupt(thread.id)
        entities = self._linker.link(request.message) if self._linker is not None else ()
        # The mode is a ceiling: conversation never enters the tool loop (MODE-008). A reply to a
        # question the loop asked ("có") looks like conversation, so it skips this check.
        if resume is None and choose_lane(request.message, entities) is Lane.COMPANION:
            yield started_event(request, thread, decision, Lane.COMPANION)
            async for event in self._companion_turn(
                request, thread, decision, budget, conversation, personal
            ):
                yield event
            return
        yield started_event(request, thread, decision, Lane.AGENTIC)
        started = monotonic()
        progress: asyncio.Queue[AgentProgress | None] = asyncio.Queue()
        # The task copies the context here, so tools see the owner, never a planner argument.
        scope = TurnScope(request.owner, request.is_guest)
        with bind_turn_scope(scope):
            task = asyncio.create_task(
                self._traced_agent_run(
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
                yield step_event(step)
            run = task.result()
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        self._record_agent_metrics(run, monotonic() - started)
        asked = await self._try_interrupt(request, thread.id, run)
        if asked is not None:
            answer, expires_at = asked
            yield TurnEvent(
                EVENT_INTERRUPT,
                {"prompt": answer.text, "options": [], "expires_at": expires_at.isoformat()},
            )
            record = self._record(
                request,
                thread,
                decision,
                answer,
                (),
                budget,
                Lane.AGENTIC,
                tool_calls=run.tool_calls,
            )
            async for event in self._deliver(request, record, answer, conversation, budget):
                yield event
            return
        lore = tuple(item for item in run.evidence if item.kind not in CONTEXT_KINDS)
        recalled = tuple(item.text for item in run.evidence if item.kind == MEMORY_KIND)
        found_web = tuple(item for item in run.evidence if item.kind == WEB_KIND)
        for event in evidence_events(lore):
            yield event
        # Recalled memory is personal context, so it neither grounds nor abstains the lore answer.
        found = AdvancedEvidence(lore, request.message, not lore, False, ())
        # The Composer reads the question that started the loop together with its reply.
        asked_about = (
            replace(request, message=f"{resume.question}\n{request.message}") if resume else request
        )
        composed = await self._composing.compose(
            asked_about,
            conversation,
            found,
            personal,
            budget,
            recalled=recalled,
            web=tuple(item.text for item in found_web),
            web_sources=tuple(agent_web_source(item) for item in found_web),
        )
        answer = bounded(request.message, composed)
        record = self._record(
            request,
            thread,
            decision,
            answer,
            self._agent_degradation(run),
            budget,
            Lane.AGENTIC,
            tool_calls=run.tool_calls,
        )
        image = self._illustrator.entity_image(found, answer)
        async for event in self._deliver(request, record, answer, conversation, budget, image):
            yield event

    async def _traced_agent_run(
        self,
        message: str,
        budget: LLMCallBudget,
        progress: Callable[[AgentProgress], None],
        *,
        resume: AgentCheckpoint | None,
        can_ask: bool,
    ) -> AgentRun:
        # Opened inside the task so child spans nest under it, and never held across a yield.
        assert self._agent is not None
        dimensions = TelemetryDimensions(mode="agentic", lane=Lane.AGENTIC.value)
        with self._telemetry.span(TraceOperation.INVOKE_AGENT, dimensions) as span:
            run = await self._agent.run(message, budget, progress, resume=resume, can_ask=can_ask)
            span.set_dimensions(TelemetryDimensions(outcome=run.stop_reason.value))
            span.set_status(_agent_span_status(run.stop_reason))
            return run

    async def _pending_interrupt(self, thread_id: UUID) -> AgentCheckpoint | None:
        if self._checkpoints is None:
            return None
        checkpoint = await self._checkpoints.take(thread_id)
        if checkpoint is not None:
            self._count_interrupt(OUTCOME_RESUMED)
        return checkpoint

    async def _try_interrupt(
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

    def _record_agent_metrics(self, run: AgentRun, seconds: float) -> None:
        """Counts only bounded labels: the stop reason is an enum, never user text (MODE-006)."""
        outcome = TelemetryDimensions(outcome=run.stop_reason.value)
        self._telemetry.count(CounterSignal.AGENT_TURNS, outcome)
        self._telemetry.count(CounterSignal.AGENT_PLANNER_CALLS, outcome, run.planner_calls)
        self._telemetry.count(CounterSignal.AGENT_TOOL_CALLS, outcome, run.tool_calls)
        if run.forced_finish:
            self._telemetry.count(CounterSignal.AGENT_FORCED_FINISH, outcome)
        self._telemetry.observe(HistogramSignal.AGENT_TURN_DURATION, seconds, outcome)

    def _agent_degradation(self, run: AgentRun) -> tuple[str, ...]:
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

    async def _conversation(self, thread_id: UUID) -> Conversation:
        summary = await self._summaries.get(thread_id) if self._summaries else None
        uncovered = await self._threads.recent_turns(
            thread_id,
            UNCOVERED_FETCH_LIMIT,
            after_turn=summary.covered_turn_id if summary else None,
        )
        # Counted once here: the window and the summary trigger both read these costs.
        costs = [turn_tokens(turn, self._count_tokens) for turn in uncovered]
        history = window_turns(uncovered, costs, self._history_budget)
        return Conversation(uncovered, sum(costs), history, summary)

    async def _deliver(
        self,
        request: TurnRequest,
        record: TurnRecord,
        answer: ComposedAnswer,
        conversation: Conversation,
        budget: LLMCallBudget,
        image: dict[str, Any] | None = None,
    ) -> AsyncIterator[TurnEvent]:
        pieces = _SENTENCE.split(answer.text)
        tokens = [TurnEvent(EVENT_TOKEN, {"delta": piece}) for piece in pieces]
        with self._telemetry.step(PERSIST_STEP):
            await self._store(request, record, answer, conversation)
        self._observe_ttft(record, budget)
        for token in tokens:
            yield token
        yield await self._completed(request.owner, record, replayed=False, image=image)

    def _observe_ttft(self, record: TurnRecord, budget: LLMCallBudget) -> None:
        """Splits first-token time by whether the turn used refine, web or vision (SLO-ADV-EXT)."""
        self._telemetry.observe(
            HistogramSignal.CHAT_TURN_TTFT,
            budget.seconds_since_start(),
            TelemetryDimensions(
                mode=record.mode_effective.value,
                lane=record.lane,
                extended="true" if budget.extended else "false",
            ),
        )

    async def _store(
        self,
        request: TurnRequest,
        record: TurnRecord,
        answer: ComposedAnswer,
        conversation: Conversation,
    ) -> None:
        answer = self._appraised(answer, conversation.labelling)
        before = await self._emotion_before(request, answer)
        stored = await self._save(request, record, answer, conversation)
        if stored is not False:
            await self._record_community(request, record, answer, before)

    @staticmethod
    def _appraised(answer: ComposedAnswer, labelling: TurnLabelling | None) -> ComposedAnswer:
        """Only a real answer carries the label to the commit; the rest keep none (EMO-005)."""
        if labelling is None:
            return answer
        if answer.status not in CONVERSATIONAL_STATUSES or answer.abstained:
            labelling.cancel()
            return answer
        return replace(answer, sentiment=labelling.sentiment())

    async def _save(
        self,
        request: TurnRequest,
        record: TurnRecord,
        answer: ComposedAnswer,
        conversation: Conversation,
    ) -> bool:
        if self._commit is not None:
            return await self._commit.commit(
                record,
                request.owner,
                answer.sentiment,
                remember=_worth_remembering(request, record),
                summary_version=self._summary_version(request, record, conversation),
            )
        stored = await self._threads.save_turn(record)
        # Only the retry that stored the turn may move emotion, so it moves once (EMO-003).
        if stored is not False and answer.sentiment and self._personal is not None:
            await self._personal.apply_sentiment(
                request.owner, answer.sentiment, message=record.question
            )
        return stored is not False

    async def _emotion_before(
        self, request: TurnRequest, answer: ComposedAnswer
    ) -> EmotionState | None:
        if request.community is None or not answer.sentiment or self._personal is None:
            return None
        return await self._personal.current_emotion(request.owner)

    async def _record_community(
        self,
        request: TurnRequest,
        record: TurnRecord,
        answer: ComposedAnswer,
        before: EmotionState | None,
    ) -> None:
        """Feeds the shared topic and mood once per stored turn, as v1 did (CONV-005)."""
        channel = request.community
        if channel is None or self._community is None:
            return
        ambient_delta: dict[str, float] = {}
        if before is not None:
            ambient_delta = AmbientMoodManager.stimulus_delta(
                before, answer.sentiment, self._ambient_stimulus_gain
            )
        await self._community.record_turn(
            guild_id=channel.guild_id,
            channel_id=channel.channel_id,
            turn_id=record.turn_id,
            owner=request.owner,
            speaker_name=channel.speaker_name,
            question=record.question,
            answer=record.answer,
            ambient_delta=ambient_delta,
        )

    def _summary_version(
        self, request: TurnRequest, record: TurnRecord, conversation: Conversation
    ) -> int | None:
        """The stored summary version when one is due; guests have no users row for the job."""
        if self._summaries is None or request.is_guest:
            return None
        due = summary_due(
            len(conversation.uncovered),
            conversation.uncovered_tokens,
            turn_tokens(record, self._count_tokens),
            self._summary_trigger,
        )
        if not due:
            return None
        return conversation.summary.version if conversation.summary else 0

    async def _completed(
        self,
        owner: str,
        record: TurnRecord,
        replayed: bool,
        image: dict[str, Any] | None = None,
    ) -> TurnEvent:
        with self._telemetry.step(LOAD_EMOTION_STEP):
            emotion = await self._personal.current_emotion(owner) if self._personal else None
        return TurnEvent(
            EVENT_COMPLETED,
            {
                "turn_id": str(record.turn_id),
                "thread_id": str(record.thread_id),
                "response": record.answer,
                "citations": list(record.citations),
                "status": record.status,
                # Content-free reason codes for clients and operators; never shown as text.
                "degraded": list(record.degraded),
                "replayed": replayed,
                "image": image,
                "emotions": emotion.values() if emotion else None,
                "emotion_caption": (
                    StateManager.get_emotion_summary_caption(emotion) if emotion else None
                ),
            },
        )

    async def _thread(self, request: TurnRequest) -> Thread:
        if request.thread_id is None and request.channel_thread_id is not None:
            return await self._threads.get_or_create(
                request.channel_thread_id,
                request.owner,
                request.channel,
                ChatMode.ADVANCED,
                is_guest=request.is_guest,
            )
        if request.thread_id is None:
            return await self._threads.create(
                request.owner, request.channel, ChatMode.ADVANCED, is_guest=request.is_guest
            )
        thread = await self._threads.get(request.thread_id, request.owner)
        if thread is None:
            raise ThreadNotFoundError(str(request.thread_id))
        return thread

    async def _personal_context(
        self, request: TurnRequest, labelling: TurnLabelling | None
    ) -> PersonalContext:
        if self._personal is None:
            return PersonalContext(EmotionState(user_id=uuid4()))
        with self._telemetry.step(LOAD_PERSONAL_STEP):
            loaded = await self._personal.load(
                request.owner, is_guest=request.is_guest, question=request.message
            )
        # The wait is outside the load step, so its trace stays the load itself.
        return loaded if labelling is None else await labelling.preview(loaded)

    def _record(
        self,
        request: TurnRequest,
        thread: Thread,
        decision: ModeDecision,
        answer: ComposedAnswer,
        degraded: tuple[str, ...],
        budget: LLMCallBudget,
        lane: Lane,
        tool_calls: int = 0,
    ) -> TurnRecord:
        if degraded:
            # Reason codes only, once per turn: no prompt, answer or user data (MON-013).
            log.warning("Turn degraded", extra={"lane": lane.value, "degraded": list(degraded)})
        return TurnRecord(
            thread_id=thread.id,
            turn_id=request.turn_id,
            question=request.message,
            answer=answer.text,
            mode_requested=decision.requested,
            mode_effective=decision.effective,
            lane=lane.value,
            status=answer.status,
            downgrade_reason=decision.downgrade_reason,
            llm_calls=budget.used_calls,
            tool_calls=tool_calls,
            input_tokens=budget.input_tokens,
            cached_input_tokens=budget.cached_input_tokens,
            output_tokens=budget.output_tokens,
            cost_usd=estimate_cost_usd(
                self._prices,
                budget.input_tokens,
                budget.cached_input_tokens,
                budget.output_tokens,
            ),
            citations=tuple(asdict(citation) for citation in answer.citations),
            degraded=degraded,
        )
