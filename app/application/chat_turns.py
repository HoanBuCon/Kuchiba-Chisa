"""One v2 chat turn as typed events: mode, retrieval, Composer, persistence (ADV-001, ADV-009)."""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import AsyncGenerator, AsyncIterator, Callable, Iterator, Mapping, Sequence
from contextlib import aclosing
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime, timedelta
from time import monotonic
from typing import Any, Protocol
from uuid import UUID, uuid4

import structlog

from app.application.agent_bulkhead import AgentBulkhead, BulkheadLease
from app.application.entity_images import EntityImageService
from app.application.turn_appraisal import TurnAppraisal, TurnLabelling
from app.application.turn_steps import (
    COMPOSE,
    CORRECTIVE,
    RETRIEVE,
    UNDERSTAND,
    VERIFY,
    WEB,
    AdvancedSteps,
)
from app.domain.entities.emotion import EmotionState
from app.domain.ingestion.entity_linking import EntityLinker
from app.domain.interfaces.agent_runtime import (
    PLANNER_STEP,
    AgentCheckpoint,
    AgentProgress,
    AgentRun,
    AgentStopReason,
    IAgentCheckpointStore,
    IAgentRuntime,
)
from app.domain.interfaces.community_context import ICommunityContext
from app.domain.interfaces.explicit_memory import IExplicitMemoryWriter, RememberOutcome
from app.domain.interfaces.image_describer import IImageDescriber, ImageDescriptionError
from app.domain.interfaces.llm_provider import LLMCallBudget, LLMError
from app.domain.interfaces.observability import (
    BudgetKind,
    CounterSignal,
    HistogramSignal,
    IOperationalTelemetry,
    NoopOperationalTelemetry,
    SpanHandle,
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
from app.domain.models.community_context import (
    ChannelState,
    CommunityPrompt,
    CommunityRequest,
)
from app.domain.models.evidence import Evidence
from app.domain.models.thread import (
    ChatMode,
    DowngradeReason,
    ModeDecision,
    Thread,
    ThreadSummary,
    TurnRecord,
    resolve_mode,
)
from app.domain.observability.steps import StepKind, register_step
from app.domain.services.agent_runtime.limits import AgentLimits
from app.domain.services.agent_tools.tool_context import TurnScope, bind_turn_scope
from app.domain.services.chisa_voice import (
    AGENT_DEFAULT_LABEL,
    AGENT_PLANNING_LABEL,
    AGENT_TOOL_LABELS,
    AGENTIC_BUSY_NOTICE,
    AGENTIC_CHANNEL_CAPPED_NOTICE,
    AGENTIC_NOT_ENTITLED_NOTICE,
    AGENTIC_ROLE_REVOKED_NOTICE,
    EVIDENCE_UNTITLED,
    INPUT_BLOCKED,
    MEMORY_CONSENT_REQUIRED,
    WEB_SOURCES_LEAD,
)
from app.domain.services.community.ambient_manager import (
    LEGACY_LEVELS,
    AmbientMoodManager,
    NoticeLevels,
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
    ContentSource,
    GuardAction,
    InjectionGuard,
)
from app.domain.services.guardrails.pii_redaction import PiiRedactor
from app.domain.services.guardrails.safety_boundaries import apply_boundaries
from app.domain.services.knowledge.advanced_retrieval import AdvancedEvidence
from app.domain.services.knowledge.composer import (
    STATUS_ANSWERED,
    WEB_KIND,
    ComposedAnswer,
    web_citation,
    web_evidence_id,
)
from app.domain.services.knowledge.context_packer import ContextPacker, PackInput, tier_of
from app.domain.services.knowledge.cues import (
    asks_acquisition,
    asks_current,
    asks_for_theory,
    search_ready,
    theory_web_query,
)
from app.domain.services.knowledge.lane_router import CHISA, Lane, choose_lane
from app.domain.services.knowledge.turn_budget import (
    Extension,
    narrow_to_companion,
    new_advanced_budget,
    request_extension,
)
from app.domain.services.knowledge.understanding import (
    IQuestionUnderstander,
    PriorTurn,
    QuestionType,
    Understanding,
    UnderstandingError,
    WebNeed,
    with_current_rule,
    with_theory_rule,
)
from app.domain.services.knowledge.web_context import (
    TIER_WEB_OTHER,
    WebContext,
    WebFindings,
    WebReason,
    WebSource,
)
from app.domain.services.remember_intent import remember_request
from app.domain.services.state_manager import StateManager
from app.domain.services.token_cost import TokenPrices, estimate_cost_usd
from app.shared.utils.token_estimator import TokenEstimator

PREPARE_STEP = register_step("prepare", StepKind.PREPARE)
LOAD_CONVERSATION_STEP = register_step("load_conversation", StepKind.PREPARE)
LOAD_PERSONAL_STEP = register_step("load_personal", StepKind.RETRIEVE)
UNDERSTAND_STEP = register_step("understand", StepKind.ROUTE)
RETRIEVE_STEP = register_step("retrieve", StepKind.RETRIEVE)
COMPOSE_STEP = register_step("compose", StepKind.GENERATE)
CONTEXT_PACK_STEP = register_step("context_pack", StepKind.PREPARE)
WEB_SEARCH_STEP = register_step("web_search", StepKind.RETRIEVE)
PERSIST_STEP = register_step("persist", StepKind.PERSIST)
# Token streaming crosses yields, so only the emotion read before completion is a span.
LOAD_EMOTION_STEP = register_step("load_emotion", StepKind.DELIVER)
ADVANCED_DEADLINE_SECONDS = 30.0
# How long the emotion commit waits for the separate label after the reply was streamed.
DEFAULT_LABEL_COMMIT_WAIT_SECONDS = 3.0
HISTORY_TOKEN_BUDGET = 1_500
SUMMARY_TRIGGER_TOKENS = 1_200
UNDERSTANDING_TURNS = 2
DEGRADED_UNDERSTANDING = "understanding_failed"
IMAGE_UNREADABLE_NOTE = "The user attached an image, but it could not be read; say so honestly."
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
_DOWNGRADE_NOTICES = {
    DowngradeReason.NOT_ENTITLED: AGENTIC_NOT_ENTITLED_NOTICE,
    DowngradeReason.ROLE_REVOKED: AGENTIC_ROLE_REVOKED_NOTICE,
    DowngradeReason.CHANNEL_CEILING: AGENTIC_CHANNEL_CAPPED_NOTICE,
    DowngradeReason.AGENTIC_BUSY: AGENTIC_BUSY_NOTICE,
}
EVENT_STARTED = "turn.started"
EVENT_STEP = "agent.step"
EVENT_INTERRUPT = "interrupt"
EVENT_EVIDENCE = "evidence.added"
EVENT_TOKEN = "token"
EVENT_COMPLETED = "turn.completed"
EVENT_FAILED = "turn.failed"
ENTITY_COLLECTION = "kb_entities"
STATUS_INPUT_BLOCKED = "input_blocked"
STATUS_BOUNDARY_REFUSED = "boundary_refused"
STATUS_INTERRUPTED = "interrupted"
STATUS_MEMORY_CONSENT_REQUIRED = "memory_consent_required"
# A refusal completes the turn without an error, so its span is degraded, not a bare "ok".
_REFUSAL_STATUSES = frozenset(
    {STATUS_INPUT_BLOCKED, STATUS_MEMORY_CONSENT_REQUIRED, STATUS_BOUNDARY_REFUSED}
)
# Keeps the whitespace, so the deltas of a turn join back into its exact text.
_SENTENCE = re.compile(r"(?<=[.!?]\s)")


def _agent_span_status(reason: AgentStopReason) -> str:
    """Planner failure is an error and other unclean stops degraded, so tail sampling keeps them."""
    if reason is AgentStopReason.PLANNER_FAILED:
        return "error"
    return "ok" if reason in _CLEAN_STOPS else "degraded"


class _TurnStream:
    """Hands events from the turn task to the generator one at a time, like a plain yield."""

    def __init__(self) -> None:
        self._events: asyncio.Queue[TurnEvent | None] = asyncio.Queue()

    async def emit(self, event: TurnEvent) -> None:
        self._events.put_nowait(event)
        # Resumes only once the client took the event, so a slow client still paces the turn.
        await self._events.join()

    def close(self) -> None:
        self._events.put_nowait(None)

    async def drain(self) -> AsyncIterator[TurnEvent]:
        while (event := await self._events.get()) is not None:
            try:
                yield event
            finally:
                self._events.task_done()


class ThreadBusyError(RuntimeError):
    """Another turn is still running in this thread (MODE-005)."""


class ThreadNotFoundError(LookupError):
    """The thread is missing or belongs to someone else; the two are not told apart."""


@dataclass(frozen=True)
class ReplyReference:
    """Another person's message the user replied to; transient, so never stored (SEC-DATA-002)."""

    author: str
    content: str = ""


@dataclass(frozen=True)
class TurnRequest:
    owner: str
    channel: str
    message: str
    turn_id: UUID
    thread_id: UUID | None = None
    mode_override: ChatMode | None = None
    can_use_agentic: bool = False
    # Set by a guild admin for the channel; it can only lower the mode (MODE-009).
    channel_ceiling: ChatMode | None = None
    is_guest: bool = True
    # Set for bots, which keep no thread id: the same channel always means the same thread.
    channel_thread_id: UUID | None = None
    # Untrusted attachments live for this turn only; nothing below stores them (MON-013).
    images: tuple[str, ...] = ()
    # Accepted for v1 parity: v2 never persists an image, so a reference is always transient.
    is_ephemeral_reference: bool = False
    # Fenced description of the images; kept out of `message`, so it is never stored or remembered.
    attachment_notes: tuple[str, ...] = ()
    # The replied-to message and its masked form for the Composer; neither is ever stored.
    reference: ReplyReference | None = None
    reference_note: str | None = None
    # Set only for a guild channel in community mode, from a verified workload (CONV-005).
    community: CommunityRequest | None = None


@dataclass(frozen=True)
class TurnEvent:
    type: str
    data: dict[str, Any]


class IEvidenceFlow(Protocol):
    async def retrieve(
        self,
        question: str,
        budget: LLMCallBudget | None = None,
        *,
        english: str | None = None,
        subqueries: Sequence[str] = (),
    ) -> AdvancedEvidence: ...


class IAnswerComposer(Protocol):
    async def compose_companion(
        self,
        question: str,
        *,
        emotion: EmotionState,
        history: list[dict[str, str]],
        memories: list[str],
        summary: str | None,
        budget: LLMCallBudget,
        web: Sequence[str] = (),
        attachments: Sequence[str] = (),
        reference: str | None = None,
        community: CommunityPrompt | None = None,
    ) -> ComposedAnswer: ...

    def compose_list(self, listed: Sequence[Evidence]) -> ComposedAnswer: ...

    async def compose(
        self,
        question: str,
        evidence: Sequence[Evidence],
        *,
        emotion: EmotionState,
        history: list[dict[str, str]],
        memories: list[str],
        summary: str | None,
        budget: LLMCallBudget,
        web: Sequence[str] = (),
        web_sources: Sequence[WebSource] = (),
        attachments: Sequence[str] = (),
        reference: str | None = None,
        community: CommunityPrompt | None = None,
    ) -> ComposedAnswer: ...


def _history(turns: list[TurnRecord]) -> list[dict[str, str]]:
    messages: list[dict[str, str]] = []
    for turn in turns:
        messages.append({"role": "user", "content": turn.question})
        messages.append({"role": "assistant", "content": turn.answer})
    return messages


def _worth_remembering(request: TurnRequest, record: TurnRecord) -> bool:
    """Guests have no long-term memory, and only conversation carries facts about the person."""
    return not request.is_guest and record.lane == Lane.COMPANION.value


@dataclass(frozen=True)
class _Conversation:
    """The thread so far: turns the summary lacks, the part of them that fits, and the summary."""

    uncovered: list[TurnRecord]
    uncovered_tokens: int
    history: list[TurnRecord]
    summary: ThreadSummary | None
    # The message's label in flight, when the turn appraises before it replies (EMO-002).
    labelling: TurnLabelling | None = None


@dataclass(frozen=True)
class _ComposeContext:
    """What the Composer is given besides the question; the Context Packer may shrink it."""

    evidence: Sequence[Evidence]
    history: list[dict[str, str]]
    memories: list[str]
    summary: str | None
    web: Sequence[str]
    attachments: Sequence[str]
    reference: str | None


@dataclass(frozen=True)
class _TurnPlan:
    lane: Lane
    english: str | None = None
    degraded: tuple[str, ...] = ()
    subqueries: tuple[str, ...] = ()
    understanding: Understanding | None = None
    # Empty unless the plan allows web; a maybe-need gives way once the corpus answers alone.
    web_query: str = ""
    web_required: bool = False
    # Theory questions search wider, because community posts and wiki pages share the budget.
    web_theory: bool = False
    # A canon question that only might need the web waits for the corpus verdict before searching.
    web_deferred: bool = False


def _web_query(understood: Understanding) -> str:
    """Theory always searches; canon and the rest only on a stated need; personal never."""
    kind = understood.question_type
    if kind is None or kind is QuestionType.PERSONAL:
        return ""
    if kind is not QuestionType.LORE_THEORY and understood.web_need is WebNeed.NONE:
        return ""
    query = understood.web_query or understood.query
    if kind is QuestionType.LORE_THEORY:
        return theory_web_query(query)
    return search_ready(query)


def _defers_web(understood: Understanding) -> bool:
    """A maybe-need on a canon question is decided by the corpus, so no search starts blindly."""
    return (
        understood.question_type is QuestionType.LORE_CANON
        and understood.web_need is WebNeed.MAYBE
    )


def _corpus_is_strong(found: AdvancedEvidence) -> bool:
    return bool(found.listed) or (bool(found.evidence) and not found.abstain)


def _speculative_reason(plan: _TurnPlan) -> WebReason:
    if plan.web_theory:
        return WebReason.THEORY
    return WebReason.REQUIRED if plan.web_required else WebReason.MAYBE


def _late_web_query(plan: _TurnPlan, found: AdvancedEvidence) -> str:
    """The search to run once retrieval is done: Refine's choice, else a deferred maybe-need."""
    if found.web_query:
        return found.web_query
    if plan.web_deferred and not _corpus_is_strong(found):
        return plan.web_query
    return ""


def _with_web_sources(
    answer: ComposedAnswer, sources: Sequence[WebSource], *, structured: bool = False
) -> ComposedAnswer:
    """Lists the web sources the answer did not cite, so none is hidden from the user (ADV-013)."""
    if not sources or answer.abstained or answer.status == STATUS_BOUNDARY_REFUSED:
        return answer
    if structured:
        cited = {citation.evidence_id for citation in answer.citations}
        rest = [source for source in sources if web_evidence_id(source) not in cited]
        # Cited sources already hold 1..n by first appearance; the rest continue after them.
        extra = tuple(
            web_citation(source, number)
            for number, source in enumerate(rest, start=len(answer.citations) + 1)
        )
        return replace(answer, citations=(*answer.citations, *extra))
    lines = (f"- {' '.join(source.title.split())}: {source.url}" for source in sources)
    return replace(answer, text="\n\n".join((answer.text, "\n".join((WEB_SOURCES_LEAD, *lines)))))


def _agent_web_source(item: Evidence) -> WebSource:
    """The agent's search has no tier policy, so its pages carry the neutral web tier."""
    url = item.provenance.source_id
    return WebSource(item.provenance.source_title or url, url, TIER_WEB_OTHER)


def _asks_world(understood: Understanding, message: str) -> bool:
    """A theory, news or acquisition wording is never small talk, whatever the LLM guessed."""
    return (
        understood.question_type in (QuestionType.LORE_THEORY, QuestionType.META_CURRENT)
        or asks_acquisition(message)
    )


def _only_chisa(entities: Sequence[str]) -> bool:
    return all(entity == CHISA for entity in entities)


LORE_KIND = "lore"
MEMORY_KIND = "memory"
# Personal and web text reach the Composer as context, never as lore, so neither is checkpointed.
CONTEXT_KINDS = frozenset({MEMORY_KIND, WEB_KIND})


def _evidence_events(items: Sequence[Evidence]) -> Iterator[TurnEvent]:
    """Only lore is announced: memory and web items never leave as a title (STD-SEC-002)."""
    return (_evidence_event(item) for item in items if item.kind == LORE_KIND)


def _evidence_event(item: Evidence) -> TurnEvent:
    provenance = item.provenance
    url = provenance.source_id if _is_http_url(provenance.source_id) else None
    return TurnEvent(
        EVENT_EVIDENCE,
        {
            "evidence_id": item.evidence_id,
            "source_kind": provenance.source_type,
            "title": provenance.source_title or EVIDENCE_UNTITLED,
            "url": url,
            "tier": tier_of(item).name.lower(),
        },
    )


def _is_http_url(value: str) -> bool:
    return value.startswith(("http://", "https://"))


def _step_event(step: AgentProgress) -> TurnEvent:
    """Only the step, a registry tool name and a fixed label leave; no prompt or arguments."""
    label = (
        AGENT_PLANNING_LABEL
        if step.tool == PLANNER_STEP
        else AGENT_TOOL_LABELS.get(step.tool, AGENT_DEFAULT_LABEL)
    )
    return TurnEvent(
        EVENT_STEP,
        {"step": step.step, "tool": step.tool, "status": step.status, "message": label},
    )


def _advanced_step(payload: dict[str, Any]) -> TurnEvent:
    return TurnEvent(EVENT_STEP, payload)


@dataclass(frozen=True)
class _Gathered:
    found: AdvancedEvidence
    web: WebFindings


def _web_outcome(steps: AdvancedSteps, web: WebFindings) -> dict[str, Any]:
    """A search that left no source, cancelled or empty, reads as skipped rather than done."""
    if web.sources:
        return steps.done(WEB, count=len(web.sources))
    return steps.skipped(WEB)


def _bounded(message: str, answer: ComposedAnswer) -> ComposedAnswer:
    """A refused reply keeps no sentiment, so it cannot move Chisa's emotions (EMO-002)."""
    check = apply_boundaries(message, answer.text, answer.intimacy)
    if check.replaced:
        if answer.pending_label is not None:
            answer.pending_label.cancel()
        return ComposedAnswer(check.text, abstained=False, status=STATUS_BOUNDARY_REFUSED)
    return replace(answer, text=check.text)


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
        label_wait_seconds: float = DEFAULT_LABEL_COMMIT_WAIT_SECONDS,
        appraisal: TurnAppraisal | None = None,
    ) -> None:
        self._appraisal = appraisal
        self._label_wait = label_wait_seconds
        self._ambient_blend_weights = ambient_blend_weights
        self._ambient_stimulus_gain = ambient_stimulus_gain
        self._citations_v2 = citations_v2
        self._web = web
        self._context_packer = context_packer
        self._corrective = corrective
        self._image_describer = image_describer
        self._community = community_context
        self._community_builder = community_builder or CommunityContextBuilder()
        self._agent = agent
        self._explicit_memory = explicit_memory
        self._agent_limits = agent_limits or AgentLimits()
        self._bulkhead = agent_bulkhead
        self._checkpoints = agent_checkpoints
        self._interrupt_ttl = interrupt_ttl_seconds
        self._threads = threads
        self._flow = flow
        self._composer = composer
        self._injection_guard = injection_guard or InjectionGuard()
        self._pii = pii or PiiRedactor()
        self._personal = personal
        self._linker = linker
        self._images = images
        self._understander = understander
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

    async def run(self, request: TurnRequest) -> AsyncIterator[TurnEvent]:
        """Runs the turn in its own task, which holds the `chat.turn` span as current."""
        # A span attached across a `yield` detaches in whichever context resumes the generator.
        stream = _TurnStream()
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

    async def _traced_turn(self, request: TurnRequest, stream: _TurnStream) -> None:
        structlog.contextvars.bind_contextvars(turn_id=str(request.turn_id))
        with self._telemetry.span(TraceOperation.CHAT_TURN, TelemetryDimensions()) as span:
            span.set_turn(request.turn_id)
            try:
                async with aclosing(self._turn_events(request)) as events:
                    async for event in events:
                        self._annotate_turn(span, event)
                        await stream.emit(event)
            except asyncio.CancelledError:
                span.set_status("cancelled", "client_cancelled")
                raise

    @staticmethod
    def _annotate_turn(span: SpanHandle, event: TurnEvent) -> None:
        """Mode and lane are known once the turn starts; the outcome once it completes."""
        if event.type == EVENT_STARTED:
            span.set_dimensions(
                TelemetryDimensions(mode=event.data["mode_effective"], lane=event.data["lane"])
            )
        elif event.type == EVENT_COMPLETED:
            span.set_status("degraded" if event.data["status"] in _REFUSAL_STATUSES else "ok")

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
            request, refusal = await self._prepare(request, thread, budget)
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
        self, request: TurnRequest, conversation: _Conversation, budget: LLMCallBudget
    ) -> TurnLabelling | None:
        if self._appraisal is None or self._personal is None:
            return None
        return self._appraisal.begin(request.message, _history(conversation.history), budget)

    async def _prepare(
        self, request: TurnRequest, thread: Thread, budget: LLMCallBudget
    ) -> tuple[TurnRequest, ComposedAnswer | None]:
        """The masked, guarded request, or the refusal that replaces the turn."""
        # Everything below reaches providers or storage, so it sees only the masked text.
        request = replace(request, message=self._pii.redact(request.message).value)
        assessment = self._injection_guard.assess(request.message, ContentSource.USER)
        if assessment.action is GuardAction.BLOCK:
            blocked = ComposedAnswer(INPUT_BLOCKED, abstained=True, status=STATUS_INPUT_BLOCKED)
            return request, blocked
        if await self._unable_to_remember(request, thread):
            declined = ComposedAnswer(
                MEMORY_CONSENT_REQUIRED, abstained=True, status=STATUS_MEMORY_CONSENT_REQUIRED
            )
            return request, declined
        return self._referenced(await self._attached(request, budget)), None

    def _referenced(self, request: TurnRequest) -> TurnRequest:
        """Masks the replied-to text like the message and drops it when it looks like an attack."""
        reference = request.reference
        if reference is None:
            return request
        author = " ".join(self._pii.redact(reference.author).value.split())
        content = " ".join(self._pii.redact(reference.content).value.split())
        verdict = self._injection_guard.assess(content, ContentSource.WEB)
        if verdict.action is not GuardAction.ALLOW:
            content = ""
        note = f'{author}: "{content}"' if content else author
        return replace(request, reference=None, reference_note=note)

    async def _attached(self, request: TurnRequest, budget: LLMCallBudget) -> TurnRequest:
        """Images become fenced per-turn notes; a failure degrades the turn, never fails it."""
        if not request.images:
            return request
        note = IMAGE_UNREADABLE_NOTE
        # Without its own call the vision step would spend the Composer's (ADV-009).
        if self._image_describer is not None and request_extension(budget, Extension.VISION):
            try:
                described = await self._image_describer.describe(request.images, budget)
            except (ImageDescriptionError, LLMError):
                log.warning("Image description failed", exc_info=True)
            else:
                safe = self._pii.redact(described).value
                verdict = self._injection_guard.assess(safe, ContentSource.IMAGE_DERIVED)
                if verdict.action is GuardAction.ALLOW:
                    note = safe
        return replace(request, images=(), attachment_notes=(note,))

    async def _refuse(
        self,
        request: TurnRequest,
        thread: Thread,
        decision: ModeDecision,
        budget: LLMCallBudget,
        answer: ComposedAnswer,
    ) -> AsyncIterator[TurnEvent]:
        yield self._started(request, thread, decision, Lane.ADVANCED)
        record = self._record(request, thread, decision, answer, (), budget, Lane.ADVANCED)
        with self._telemetry.step(PERSIST_STEP):
            await self._threads.save_turn(record)
        yield await self._completed(request.owner, record, replayed=False)

    async def _unable_to_remember(self, request: TurnRequest, thread: Thread) -> bool:
        """Writes an explicit "remember this" now (MEM-006); True when consent is missing."""
        content = remember_request(request.message)
        if content is None or self._explicit_memory is None:
            return False
        if request.is_guest:
            return True
        try:
            outcome = await self._explicit_memory.remember(
                request.owner, str(thread.id), content, str(request.turn_id)
            )
        except Exception:  # noqa: BLE001 - a failed write must not cost the person their answer
            log.warning("Explicit memory write failed", exc_info=True)
            return False
        return outcome is RememberOutcome.NO_CONSENT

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
        conversation: _Conversation,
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
            plan = await self._plan(request, conversation.history, budget)
        planning_seconds = monotonic() - planning_started
        yield self._started(request, thread, decision, plan.lane)
        if plan.lane is Lane.COMPANION:
            async for event in self._companion_turn(
                request, thread, decision, budget, conversation, personal
            ):
                yield event
            return
        yield _advanced_step(steps.done_after(UNDERSTAND, planning_seconds))
        gathered: _Gathered | None = None
        async for item in self._gather(request, plan, budget, steps):
            if isinstance(item, _Gathered):
                gathered = item
            else:
                yield item
        assert gathered is not None
        found, web = gathered.found, gathered.web
        degraded = (*plan.degraded, *found.degraded, *web.degraded)
        for event in _evidence_events(found.evidence):
            yield event
        yield _advanced_step(steps.started(COMPOSE))
        composed = await self._compose_grounded(
            request, conversation, found, web, personal, budget
        )
        answer = _with_web_sources(
            _bounded(request.message, composed), web.sources, structured=self._citations_v2
        )
        answer = self._with_citation_images(answer, found)
        yield _advanced_step(steps.done(VERIFY))
        record = self._record(request, thread, decision, answer, degraded, budget, Lane.ADVANCED)
        image = self._entity_image(found, answer)
        async for event in self._deliver(request, record, answer, conversation, budget, image):
            yield event

    async def _gather(
        self,
        request: TurnRequest,
        plan: _TurnPlan,
        budget: LLMCallBudget,
        steps: AdvancedSteps,
    ) -> AsyncIterator[TurnEvent | _Gathered]:
        """Retrieves lore beside the speculative web search, announcing each step as it goes."""
        web_task = self._start_web(request, plan)
        try:
            yield _advanced_step(steps.started(RETRIEVE))
            if web_task is not None:
                yield _advanced_step(steps.started(WEB))
            found = await self._retrieve(request, plan, budget)
            yield _advanced_step(steps.done(RETRIEVE, count=len(found.evidence)))
            if found.expanded:
                yield _advanced_step(steps.done(CORRECTIVE))
            late_query = _late_web_query(plan, found)
            late_web = web_task is None and self._web is not None and bool(late_query)
            if late_web:
                yield _advanced_step(steps.started(WEB))
            web = await self._join_web(web_task, request, plan, late_query, found, budget)
            if web_task is not None or late_web:
                yield _advanced_step(_web_outcome(steps, web))
            yield _Gathered(found, web)
        finally:
            if web_task is not None and not web_task.done():
                web_task.cancel()

    async def _retrieve(
        self, request: TurnRequest, plan: _TurnPlan, budget: LLMCallBudget
    ) -> AdvancedEvidence:
        with self._telemetry.step(RETRIEVE_STEP):
            # The plan goes along only under the flag, so a flag-off call is unchanged.
            extra = {"plan": plan.understanding} if self._corrective else {}
            return await self._flow.retrieve(
                request.message,
                budget,
                english=plan.english,
                subqueries=plan.subqueries,
                **extra,
            )

    async def _compose_grounded(
        self,
        request: TurnRequest,
        conversation: _Conversation,
        found: AdvancedEvidence,
        web: WebFindings,
        personal: asyncio.Task[PersonalContext],
        budget: LLMCallBudget,
    ) -> ComposedAnswer:
        """One natural answer from the corpus, the web or both; the citations show each tier."""
        return await self._compose(
            request,
            conversation,
            found,
            personal,
            budget,
            web=web.texts,
            web_sources=web.sources,
        )

    def _start_web(self, request: TurnRequest, plan: _TurnPlan) -> asyncio.Task[WebFindings] | None:
        if self._web is None or not plan.web_query or plan.web_deferred:
            return None
        search = self._search_web(
            self._web,
            request,
            plan.web_query,
            _speculative_reason(plan),
            wide=plan.web_theory,
            patient=plan.web_required,
        )
        return asyncio.create_task(search)

    async def _search_web(
        self,
        web: WebContext,
        request: TurnRequest,
        query: str,
        reason: WebReason,
        *,
        wide: bool = False,
        patient: bool = False,
    ) -> WebFindings:
        with self._telemetry.step(WEB_SEARCH_STEP) as span:
            findings = await web.find(
                query,
                wide=wide,
                patient=patient,
                reason=reason,
            )
            span.set_web_search(len(findings.sources), findings.timed_out)
            if findings.degraded:
                span.set_status("degraded")
            return findings

    async def _join_web(
        self,
        task: asyncio.Task[WebFindings] | None,
        request: TurnRequest,
        plan: _TurnPlan,
        late_query: str,
        found: AdvancedEvidence,
        budget: LLMCallBudget,
    ) -> WebFindings:
        if task is None:
            # Refine (ADV-012) or a deferred maybe-need sends the question to the web late.
            if self._web is None or not late_query:
                return WebFindings()
            reason = WebReason.REFINE if found.web_query else WebReason.DEFERRED
            findings = await self._search_web(
                self._web, request, late_query, reason, wide=plan.web_theory
            )
        elif not plan.web_required and _corpus_is_strong(found):
            task.cancel()
            return WebFindings()
        else:
            findings = await task
        if findings.texts:
            request_extension(budget, Extension.WEB)
        return findings

    async def _companion_turn(
        self,
        request: TurnRequest,
        thread: Thread,
        decision: ModeDecision,
        budget: LLMCallBudget,
        conversation: _Conversation,
        personal: asyncio.Task[PersonalContext],
    ) -> AsyncIterator[TurnEvent]:
        companion = await self._companion(request, conversation, personal, budget)
        answer = _bounded(request.message, companion)
        record = self._record(request, thread, decision, answer, (), budget, Lane.COMPANION)
        async for event in self._deliver(request, record, answer, conversation, budget):
            yield event

    async def _answer_agentic(
        self,
        request: TurnRequest,
        thread: Thread,
        decision: ModeDecision,
        budget: LLMCallBudget,
        conversation: _Conversation,
        personal: asyncio.Task[PersonalContext],
    ) -> AsyncIterator[TurnEvent]:
        assert self._agent is not None
        resume = await self._pending_interrupt(thread.id)
        entities = self._linker.link(request.message) if self._linker is not None else ()
        # The mode is a ceiling: conversation never enters the tool loop (MODE-008). A reply to a
        # question the loop asked ("có") looks like conversation, so it skips this check.
        if resume is None and choose_lane(request.message, entities) is Lane.COMPANION:
            yield self._started(request, thread, decision, Lane.COMPANION)
            async for event in self._companion_turn(
                request, thread, decision, budget, conversation, personal
            ):
                yield event
            return
        yield self._started(request, thread, decision, Lane.AGENTIC)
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
                yield _step_event(step)
            run = task.result()
        finally:
            task.cancel()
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
        for event in _evidence_events(lore):
            yield event
        # Recalled memory is personal context, so it neither grounds nor abstains the lore answer.
        found = AdvancedEvidence(lore, request.message, not lore, False, ())
        # The Composer reads the question that started the loop together with its reply.
        asked_about = (
            replace(request, message=f"{resume.question}\n{request.message}") if resume else request
        )
        composed = await self._compose(
            asked_about,
            conversation,
            found,
            personal,
            budget,
            recalled=recalled,
            web=tuple(item.text for item in found_web),
            web_sources=tuple(_agent_web_source(item) for item in found_web),
        )
        answer = _bounded(request.message, composed)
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
        image = self._entity_image(found, answer)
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
        asked = _bounded(request.message, asked)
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

    async def _conversation(self, thread_id: UUID) -> _Conversation:
        summary = await self._summaries.get(thread_id) if self._summaries else None
        uncovered = await self._threads.recent_turns(
            thread_id,
            UNCOVERED_FETCH_LIMIT,
            after_turn=summary.covered_turn_id if summary else None,
        )
        # Counted once here: the window and the summary trigger both read these costs.
        costs = [turn_tokens(turn, self._count_tokens) for turn in uncovered]
        history = window_turns(uncovered, costs, self._history_budget)
        return _Conversation(uncovered, sum(costs), history, summary)

    async def _deliver(
        self,
        request: TurnRequest,
        record: TurnRecord,
        answer: ComposedAnswer,
        conversation: _Conversation,
        budget: LLMCallBudget,
        image: dict[str, Any] | None = None,
    ) -> AsyncIterator[TurnEvent]:
        pieces = _SENTENCE.split(answer.text)
        tokens = [TurnEvent(EVENT_TOKEN, {"delta": piece}) for piece in pieces]
        try:
            if answer.pending_label is None:
                with self._telemetry.step(PERSIST_STEP):
                    await self._store(request, record, answer, conversation)
                self._observe_ttft(record, budget)
                for token in tokens:
                    yield token
            else:
                # The reply never waits for its label: it streams first, then emotion commits.
                self._observe_ttft(record, budget)
                for token in tokens:
                    yield token
                with self._telemetry.step(PERSIST_STEP):
                    await self._store(request, record, answer, conversation)
            yield await self._completed(request.owner, record, replayed=False, image=image)
        finally:
            if answer.pending_label is not None:
                answer.pending_label.cancel()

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
        conversation: _Conversation,
    ) -> None:
        answer = self._appraised(answer, conversation.labelling)
        answer = await self._labelled(answer)
        before = await self._emotion_before(request, answer)
        stored = await self._save(request, record, answer, conversation)
        if stored is not False:
            await self._record_community(request, record, answer, before)

    @staticmethod
    def _appraised(answer: ComposedAnswer, labelling: TurnLabelling | None) -> ComposedAnswer:
        """Only a real answer carries the label to the commit; the rest keep none (EMO-005)."""
        if labelling is None:
            return answer
        if answer.status != STATUS_ANSWERED or answer.abstained:
            labelling.cancel()
            return answer
        return replace(answer, sentiment=labelling.sentiment())

    async def _labelled(self, answer: ComposedAnswer) -> ComposedAnswer:
        """Waits a short, bounded time for the separate label; late or failed means no change."""
        if answer.pending_label is None:
            return answer
        sentiment = await answer.pending_label.resolve(self._label_wait)
        return replace(answer, sentiment=sentiment, pending_label=None)

    async def _save(
        self,
        request: TurnRequest,
        record: TurnRecord,
        answer: ComposedAnswer,
        conversation: _Conversation,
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
        self, request: TurnRequest, record: TurnRecord, conversation: _Conversation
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

    def _with_citation_images(
        self, answer: ComposedAnswer, found: AdvancedEvidence
    ) -> ComposedAnswer:
        """Entity pages get their main image on the citation card; every other source has none."""
        if not self._citations_v2 or self._images is None or not answer.citations:
            return answer
        entities = {
            item.evidence_id: item.provenance.source_id
            for item in found.evidence
            if item.provenance.collection == ENTITY_COLLECTION
        }
        return replace(
            answer,
            citations=tuple(
                replace(citation, image=self._images.for_entity(entities[citation.evidence_id]))
                if citation.evidence_id in entities
                else citation
                for citation in answer.citations
            ),
        )

    def _entity_image(
        self, found: AdvancedEvidence, answer: ComposedAnswer
    ) -> dict[str, Any] | None:
        """Only a grounded answer about exactly one entity shows an image (KNW-010)."""
        if self._images is None or answer.abstained or found.abstain or found.listed:
            return None
        titles = {
            item.provenance.source_id
            for item in found.evidence
            if item.provenance.collection == ENTITY_COLLECTION
        }
        return self._images.for_entity(next(iter(titles))) if len(titles) == 1 else None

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

    async def _plan(
        self, request: TurnRequest, history: list[TurnRecord], budget: LLMCallBudget
    ) -> _TurnPlan:
        entities = self._linker.link(request.message) if self._linker is not None else ()
        lane = choose_lane(request.message, entities)
        # Rules that are sure of the lane leave nothing for the understander to decide (ADV-003).
        if lane is Lane.COMPANION or self._understander is None:
            if lane is Lane.COMPANION:
                self._count_understanding("skipped_rules")
                narrow_to_companion(budget)
            return self._rule_plan(lane, request.message, entities=entities)
        recent = history[-UNDERSTANDING_TURNS:]
        previous = [PriorTurn(turn.question, turn.answer) for turn in recent]
        try:
            understood = await self._understander.understand(request.message, previous, budget)
        except UnderstandingError:
            # The message itself is the query, so retrieval does not spend a second call.
            return self._rule_plan(
                lane, request.message, (DEGRADED_UNDERSTANDING,), entities
            )
        understood = with_current_rule(
            with_theory_rule(understood, request.message, entities), request.message
        )
        if (
            understood.lane is Lane.COMPANION
            and _only_chisa(entities)
            and not _asks_world(understood, request.message)
        ):
            return _TurnPlan(Lane.COMPANION)
        # A lore question sent to companion would be answered from nothing, so it stays grounded.
        if understood.lane is Lane.COMPANION:
            self._count_understanding("overridden")
        return _TurnPlan(
            Lane.ADVANCED,
            understood.query or request.message,
            subqueries=understood.subqueries,
            understanding=understood,
            web_query=_web_query(understood),
            # A theory is searched whatever the corpus holds, so a strong corpus never cancels it.
            web_required=understood.web_need is WebNeed.REQUIRED
            or understood.question_type is QuestionType.LORE_THEORY,
            web_theory=understood.question_type is QuestionType.LORE_THEORY,
            web_deferred=_defers_web(understood),
        )

    @staticmethod
    def _rule_plan(
        lane: Lane,
        message: str,
        degraded: tuple[str, ...] = (),
        entities: Sequence[str] = (),
    ) -> _TurnPlan:
        """Without an understanding, theory wording alone still sends the message to the web."""
        anchored = any(entity != CHISA for entity in entities)
        theory = lane is Lane.ADVANCED and asks_for_theory(message, has_entity=anchored)
        current = lane is Lane.ADVANCED and not theory and asks_current(message)
        web_query = search_ready(message)
        return _TurnPlan(
            lane,
            message if degraded else None,
            degraded,
            web_query=web_query if theory or current else "",
            web_required=theory or current,
            web_theory=theory,
        )

    def _count_understanding(self, outcome: str) -> None:
        self._telemetry.count(
            CounterSignal.QUESTION_UNDERSTANDING, TelemetryDimensions(outcome=outcome)
        )

    async def _companion(
        self,
        request: TurnRequest,
        conversation: _Conversation,
        personal: asyncio.Task[PersonalContext],
        budget: LLMCallBudget,
        recalled: tuple[str, ...] = (),
        web: tuple[str, ...] = (),
    ) -> ComposedAnswer:
        loaded = await personal
        community, emotion = await self._community_prompt(request, loaded.emotion)
        with self._telemetry.step(COMPOSE_STEP):
            return await self._composer.compose_companion(
                request.message,
                emotion=emotion,
                history=_history(conversation.history),
                memories=[*loaded.memories, *recalled],
                summary=conversation.summary.summary if conversation.summary else None,
                budget=budget,
                web=web,
                attachments=request.attachment_notes,
                reference=request.reference_note,
                community=community,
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

    @staticmethod
    def _started(
        request: TurnRequest, thread: Thread, decision: ModeDecision, lane: Lane
    ) -> TurnEvent:
        reason = decision.downgrade_reason
        return TurnEvent(
            EVENT_STARTED,
            {
                "turn_id": str(request.turn_id),
                "thread_id": str(thread.id),
                "mode_effective": decision.effective.value,
                "lane": lane.value,
                "downgrade_reason": reason.value if reason else None,
                "notice": _DOWNGRADE_NOTICES.get(reason) if reason else None,
            },
        )

    async def _compose(
        self,
        request: TurnRequest,
        conversation: _Conversation,
        found: AdvancedEvidence,
        personal: asyncio.Task[PersonalContext],
        budget: LLMCallBudget,
        recalled: tuple[str, ...] = (),
        web: tuple[str, ...] = (),
        web_sources: tuple[WebSource, ...] = (),
    ) -> ComposedAnswer:
        if found.listed:
            return self._composer.compose_list(found.listed)
        loaded = await personal
        community, emotion = await self._community_prompt(request, loaded.emotion)
        context = _ComposeContext(
            evidence=() if found.abstain else found.evidence,
            history=_history(conversation.history),
            memories=[*loaded.memories, *recalled],
            summary=conversation.summary.summary if conversation.summary else None,
            web=web,
            attachments=request.attachment_notes,
            reference=request.reference_note,
        )
        if self._context_packer is not None and context.evidence:
            context = await self._packed(found, context)
        with self._telemetry.step(COMPOSE_STEP):
            return await self._composer.compose(
                request.message,
                context.evidence,
                emotion=emotion,
                history=context.history,
                memories=context.memories,
                summary=context.summary,
                budget=budget,
                web=context.web,
                web_sources=web_sources,
                attachments=context.attachments,
                reference=context.reference,
                community=community,
            )

    async def _packed(self, found: AdvancedEvidence, context: _ComposeContext) -> _ComposeContext:
        """Fits every prompt section to its budget; only the token counts reach the trace."""
        assert self._context_packer is not None
        with self._telemetry.step(CONTEXT_PACK_STEP) as span:
            packed = await self._context_packer.pack(
                PackInput(
                    # English, like the evidence it ranks sentences against.
                    question=found.query,
                    sub_queries=found.subqueries,
                    evidence=context.evidence,
                    history=context.history,
                    memories=context.memories,
                    summary=context.summary,
                    web=context.web,
                    attachments=context.attachments,
                    reference=context.reference,
                )
            )
            span.set_section_tokens({section.value: n for section, n in packed.tokens.items()})
            if packed.degraded:
                # Fell back to plain truncation; the turn still answers, but the trace shows it.
                span.set_status("degraded")
        return _ComposeContext(
            evidence=packed.evidence,
            history=list(packed.history),
            memories=list(packed.memories),
            summary=packed.summary,
            web=packed.web,
            attachments=packed.attachments,
            reference=packed.reference,
        )

    async def _community_prompt(
        self, request: TurnRequest, emotion: EmotionState
    ) -> tuple[CommunityPrompt | None, EmotionState]:
        """Fenced channel context, plus the speaker's mood blended with the room's (CONV-005)."""
        channel = request.community
        if channel is None:
            return None, emotion
        state = (
            await self._community.load(channel.guild_id, channel.channel_id)
            if self._community is not None
            else ChannelState()
        )
        blended = emotion.read_with(speaker=emotion)
        self._blend_ambient(blended, state.ambient or {})
        prompt = self._community_builder.prompt(
            channel.lines,
            speaker_name=channel.speaker_name,
            channel_name=channel.channel_name,
            guild_name=channel.guild_name,
            topic_summary=state.topic_summary,
            ambient=AmbientMoodManager.describe_ambient_mood(
                state.ambient, self._notice_levels()
            ),
        )
        return prompt, blended

    def _notice_levels(self) -> NoticeLevels:
        """The blend flag also moves the room note's levels from absolute to baseline-relative."""
        if self._ambient_blend_weights is None:
            return LEGACY_LEVELS
        return AmbientMoodManager.SHIFT_LEVELS

    def _blend_ambient(self, emotion: EmotionState, ambient: Mapping[str, float]) -> None:
        if self._ambient_blend_weights is None:
            AmbientMoodManager.synthesize_ambient_into_emotion(emotion, dict(ambient))
            return
        AmbientMoodManager.blend_ambient_into_emotion(
            emotion, ambient, self._ambient_blend_weights
        )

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
