"""Stores a finished turn once, feeds what follows from it and streams the reply (MODE-006)."""

from __future__ import annotations

import logging
import re
from collections.abc import AsyncIterator
from dataclasses import asdict, replace
from typing import Any

from app.application.turn_appraisal import TurnLabelling
from app.application.turns.contracts import TurnEvent, TurnRequest
from app.application.turns.conversation import Conversation
from app.application.turns.events import EVENT_COMPLETED, EVENT_TOKEN
from app.domain.entities.emotion import EmotionState
from app.domain.interfaces.community_context import ICommunityContext
from app.domain.interfaces.llm_provider import LLMCallBudget
from app.domain.interfaces.observability import (
    HistogramSignal,
    IOperationalTelemetry,
    TelemetryDimensions,
)
from app.domain.interfaces.personal_context import IPersonalContext
from app.domain.interfaces.threads import IThreadStore, IThreadSummaryStore, ITurnCommit
from app.domain.models.thread import ModeDecision, Thread, TurnRecord
from app.domain.observability.steps import StepKind, register_step
from app.domain.services.community.ambient_manager import AmbientMoodManager
from app.domain.services.conversation_window import TokenCounter, summary_due, turn_tokens
from app.domain.services.knowledge.composer import CONVERSATIONAL_STATUSES, ComposedAnswer
from app.domain.services.knowledge.lane_router import Lane
from app.domain.services.state_manager import StateManager
from app.domain.services.token_cost import TokenPrices, estimate_cost_usd

PERSIST_STEP = register_step("persist", StepKind.PERSIST)
# Token streaming crosses yields, so only the emotion read before completion is a span.
LOAD_EMOTION_STEP = register_step("load_emotion", StepKind.DELIVER)
# Keeps the whitespace, so the deltas of a turn join back into its exact text.
_SENTENCE = re.compile(r"(?<=[.!?]\s)")
log = logging.getLogger(__name__)


def worth_remembering(request: TurnRequest, record: TurnRecord) -> bool:
    """Guests have no long-term memory, and only conversation carries facts about the person."""
    return not request.is_guest and record.lane == Lane.COMPANION.value


class TurnDelivery:
    def __init__(
        self,
        threads: IThreadStore,
        commit: ITurnCommit | None,
        summaries: IThreadSummaryStore | None,
        personal: IPersonalContext | None,
        community_context: ICommunityContext | None,
        telemetry: IOperationalTelemetry,
        prices: TokenPrices,
        count_tokens: TokenCounter,
        summary_trigger_tokens: int,
        ambient_stimulus_gain: float,
    ) -> None:
        self._threads = threads
        self._commit = commit
        self._summaries = summaries
        self._personal = personal
        self._community = community_context
        self._telemetry = telemetry
        self._prices = prices
        self._count_tokens = count_tokens
        self._summary_trigger = summary_trigger_tokens
        self._ambient_stimulus_gain = ambient_stimulus_gain

    async def deliver(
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
        yield await self.completed(request.owner, record, replayed=False, image=image)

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
                remember=worth_remembering(request, record),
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

    async def completed(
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

    def record(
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

    async def save_refusal(self, record: TurnRecord) -> None:
        """A refused turn is stored for history but moves no emotion, memory or community state."""
        with self._telemetry.step(PERSIST_STEP):
            await self._threads.save_turn(record)
