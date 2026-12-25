"""EMO-002, EMO-003, EMO-009: the turn labels the act first and the prompt shows its effect."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from typing import Any
from uuid import UUID, uuid4

import pytest

from app.application.chat_turns import (
    EVENT_COMPLETED,
    AdvancedTurnService,
    TurnRequest,
)
from app.application.turn_appraisal import TurnAppraisal
from app.application.turns.delivery import TurnDelivery
from app.domain.entities.emotion import EmotionState
from app.domain.interfaces.llm_provider import (
    LLMInvalidResponseError,
    LLMPurpose,
    LLMResponse,
    StructuredPrompt,
)
from app.domain.interfaces.personal_context import PersonalContext
from app.domain.models.community_context import CommunityLine, CommunityRequest
from app.domain.models.thread import ChatMode
from app.domain.services.emotion_engine import EmotionEngine
from app.domain.services.emotion_labeller import EmotionLabeller
from app.domain.services.knowledge.composer import STATUS_ANSWERED, ComposedAnswer
from app.domain.services.resona.turn_update import ResonaFlags, pick_directive, read_state
from tests.unit.test_chat_turns import Commit, Composer, Flow, Lock, Threads

FLAGS = ResonaFlags(decay_on_read=True, relationship_on=True, mood_on=True)
ENGINE = EmotionEngine()
RUDE = {"user_act": "rude", "strength": "high"}
COMPANION_MESSAGE = "Mày dở tệ, đồ rác."
LORE_MESSAGE = "Tacet Field là gì?"
AGENTIC = {"mode_override": ChatMode.AGENTIC, "can_use_agentic": True}


def _stored() -> EmotionState:
    now = int(__import__("time").time() * 1000)
    return EmotionState(
        user_id=uuid4(),
        trust=0.9,
        attachment=0.8,
        trust_peak=0.9,
        attachment_peak=0.8,
        updated_at=now - 60_000,
    )


class StoredPersonal:
    """Loads a stored row the way production does: the read state and the raw row beside it."""

    def __init__(self, stored: EmotionState) -> None:
        self.stored = stored
        self.sentiments: list[Any] = []

    async def load(self, owner, *, is_guest, question):
        shown = read_state(ENGINE, self.stored, FLAGS)
        return PersonalContext(shown, stored_emotion=self.stored)

    async def apply_sentiment(self, owner, sentiment, message=None):
        self.sentiments.append(sentiment)

    async def current_emotion(self, owner):
        return self.stored


class LabelLLM:
    """Answers the label call after `delay`; remembers the calls and whether one was cancelled."""

    def __init__(self, labels: Any = RUDE, delay: float = 0.0) -> None:
        self.labels = labels
        self.delay = delay
        self.calls: list[StructuredPrompt] = []
        self.started = asyncio.Event()
        self.cancelled = False
        self.reserved: list[int | None] = []

    async def generate(self, prompt: StructuredPrompt) -> LLMResponse:
        assert prompt.purpose is LLMPurpose.EMOTION_LABELLING
        self.reserved.append(prompt.call_budget.reserve(prompt.purpose.value))
        self.calls.append(prompt)
        self.started.set()
        try:
            await asyncio.sleep(self.delay)
        except asyncio.CancelledError:
            self.cancelled = True
            raise
        if isinstance(self.labels, Exception):
            raise self.labels
        return LLMResponse(raw_content="{}", parsed=self.labels)


class SeeingComposer(Composer):
    """Remembers the emotion each reply is composed under and whether it still had a call slot."""

    def __init__(self, pause: float = 0.0) -> None:
        super().__init__()
        self.emotions: list[EmotionState] = []
        self.slots: list[bool] = []
        self.pause = pause

    async def _answer(self, context: dict[str, Any]) -> ComposedAnswer:
        self.emotions.append(context["emotion"])
        self.slots.append(context["budget"].reserve() is not None)
        await asyncio.sleep(self.pause)
        return ComposedAnswer("Câu một. Câu hai.", False)

    async def compose(self, question, evidence, **context):
        return await self._answer(context)

    async def compose_companion(self, question, **context):
        return await self._answer(context)


def _service(
    llm: LabelLLM,
    composer: SeeingComposer,
    stored: EmotionState,
    *,
    wait: float = 1.0,
    commit: Commit | None = None,
    **options: Any,
):
    appraisal = TurnAppraisal(EmotionLabeller(llm, timeout_seconds=60), ENGINE, FLAGS, wait)
    personal = StoredPersonal(stored)
    service = AdvancedTurnService(
        Threads(),
        Flow(),
        composer,
        personal=personal,
        commit=commit,
        lock=Lock(),
        appraisal=appraisal,
        **options,
    )
    return service, personal


def _assert_stored_read(shown: EmotionState, stored: EmotionState) -> None:
    """The unlabelled prompt state; the clock moves a little between two reads, so approximately."""
    before = read_state(ENGINE, stored, FLAGS)
    assert shown.irritation == pytest.approx(before.irritation, abs=1e-3)
    assert shown.trust == pytest.approx(before.trust, abs=1e-3)
    assert pick_directive(shown) == pick_directive(before)


def _request(message: str, **changes: Any) -> TurnRequest:
    base = TurnRequest(owner="u1", channel="web", message=message, turn_id=uuid4())
    return replace(base, **changes)


async def _run(service: AdvancedTurnService, request: TurnRequest) -> list:
    return [event async for event in service.run(request)]


async def test_the_label_is_merged_before_the_reply_on_the_companion_lane() -> None:
    stored = _stored()
    llm, composer, commit = LabelLLM(), SeeingComposer(), Commit()
    service, _ = _service(llm, composer, stored, commit=commit)

    await _run(service, _request(COMPANION_MESSAGE))

    shown = composer.emotions[0]
    before = read_state(ENGINE, stored, FLAGS)
    assert shown.irritation > before.irritation
    assert pick_directive(shown) != pick_directive(before)
    assert shown.updated_at == stored.updated_at


async def test_the_label_is_merged_before_the_reply_on_the_advanced_lane() -> None:
    stored = _stored()
    llm, composer = LabelLLM(), SeeingComposer()
    service, _ = _service(llm, composer, stored)

    await _run(service, _request(LORE_MESSAGE))

    assert composer.emotions[0].irritation > read_state(ENGINE, stored, FLAGS).irritation


async def test_the_label_commits_once_with_its_source() -> None:
    commit = Commit()
    service, _ = _service(LabelLLM(), SeeingComposer(), _stored(), commit=commit)

    await _run(service, _request(COMPANION_MESSAGE))

    assert len(commit.calls) == 1
    sentiment = commit.calls[0][2]
    assert (sentiment["user_act"], sentiment["label_source"]) == ("rude", "labeller")


async def test_the_reply_and_the_label_both_keep_a_call_slot_on_the_companion_lane() -> None:
    llm, composer = LabelLLM(delay=0.05), SeeingComposer()
    service, _ = _service(llm, composer, _stored())

    await _run(service, _request(COMPANION_MESSAGE))

    assert llm.reserved[0] is not None
    assert composer.slots == [True]


async def test_a_label_past_the_deadline_leaves_the_prompt_on_the_stored_state() -> None:
    stored = _stored()
    llm, composer, commit = LabelLLM(delay=30), SeeingComposer(), Commit()
    service, _ = _service(llm, composer, stored, wait=0.05, commit=commit)

    await _run(service, _request(COMPANION_MESSAGE))

    _assert_stored_read(composer.emotions[0], stored)
    assert commit.calls[0][2] == {"label_source": "fallback", "label_reason": "timeout"}
    assert llm.cancelled


async def test_a_label_that_arrives_late_is_still_committed_once() -> None:
    stored = _stored()
    llm, composer, commit = LabelLLM(delay=0.1), SeeingComposer(pause=0.4), Commit()
    service, _ = _service(llm, composer, stored, wait=0.01, commit=commit)

    await _run(service, _request(COMPANION_MESSAGE))

    _assert_stored_read(composer.emotions[0], stored)
    assert len(commit.calls) == 1
    assert commit.calls[0][2]["user_act"] == "rude"


async def test_a_failed_label_changes_nothing_and_the_turn_still_answers() -> None:
    stored = _stored()
    llm = LabelLLM(LLMInvalidResponseError("bad json"))
    composer, commit = SeeingComposer(), Commit()
    service, _ = _service(llm, composer, stored, commit=commit)

    events = await _run(service, _request(COMPANION_MESSAGE))

    _assert_stored_read(composer.emotions[0], stored)
    assert commit.calls[0][2] == {"label_source": "fallback", "label_reason": "failed"}
    assert events[-1].type == EVENT_COMPLETED


async def test_a_replayed_turn_costs_no_label_call() -> None:
    llm = LabelLLM()
    service, _ = _service(llm, SeeingComposer(), _stored())
    request = _request(COMPANION_MESSAGE)
    thread_id = UUID((await _run(service, request))[-1].data["thread_id"])
    first = len(llm.calls)

    replayed = await _run(service, replace(request, thread_id=thread_id))

    assert first == 1 and len(llm.calls) == 1
    assert replayed[-1].data["replayed"] is True


async def test_the_label_runs_beside_the_agent_loop() -> None:
    llm, composer = LabelLLM(delay=0.02), SeeingComposer()

    class Runtime:
        saw_label_started = False

        async def run(self, question, budget, progress=None, **options):
            from app.domain.interfaces.agent_runtime import AgentRun, AgentStopReason

            await asyncio.wait_for(llm.started.wait(), timeout=1)
            Runtime.saw_label_started = True
            return AgentRun((), AgentStopReason.NO_ACTION, 0, 0)

    service, _ = _service(llm, composer, _stored(), agent=Runtime())

    await _run(service, _request(LORE_MESSAGE, **AGENTIC))

    assert Runtime.saw_label_started
    assert composer.emotions[0].irritation > read_state(ENGINE, _stored(), FLAGS).irritation


async def test_abandoning_the_turn_cancels_the_label_call() -> None:
    llm = LabelLLM(delay=30)
    service, _ = _service(llm, SeeingComposer(), _stored(), wait=60)
    events = service.run(_request(COMPANION_MESSAGE))

    task = asyncio.create_task(events.__anext__())
    await asyncio.wait_for(llm.started.wait(), timeout=1)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    await events.aclose()
    await asyncio.sleep(0.05)

    assert llm.cancelled


def _guild() -> CommunityRequest:
    return CommunityRequest(
        guild_id="g1",
        channel_id="c1",
        speaker_name="An",
        channel_name="chat",
        guild_name="Guild",
        lines=(CommunityLine("Binh", "Chào mọi người"),),
    )


async def test_a_guild_prompt_shows_the_speakers_own_state_including_this_turn() -> None:
    stored = _stored()
    llm, composer = LabelLLM(), SeeingComposer()
    service, _ = _service(llm, composer, stored)

    await _run(service, _request(COMPANION_MESSAGE, community=_guild()))

    speaker = composer.emotions[0].read.speaker
    assert speaker is not None
    assert speaker.irritation > read_state(ENGINE, stored, FLAGS).irritation


def test_only_an_answered_reply_carries_the_label_to_the_commit() -> None:
    answered = ComposedAnswer("x", False, status=STATUS_ANSWERED)

    class Labelling:
        cancelled = 0

        def sentiment(self):
            return {"user_act": "rude"}

        def cancel(self):
            Labelling.cancelled += 1

    labelling = Labelling()
    appraised = TurnDelivery._appraised
    assert appraised(answered, labelling).sentiment == {"user_act": "rude"}
    for status in ("interrupted", "boundary_refused", "listed", "no_evidence"):
        assert appraised(replace(answered, status=status), labelling).sentiment == {}
    assert appraised(replace(answered, abstained=True), labelling).sentiment == {}
    assert Labelling.cancelled == 5
    assert appraised(answered, None) is answered


class ReplyAndLabelLLM:
    """One gateway fake for both calls, as the real Composer and labeller share it."""

    async def generate(self, prompt: StructuredPrompt) -> LLMResponse:
        prompt.call_budget.reserve(prompt.purpose.value)
        if prompt.purpose is LLMPurpose.EMOTION_LABELLING:
            return LLMResponse(raw_content="{}", parsed=RUDE)
        return LLMResponse(raw_content="{}", parsed={"response": "Dạ, Chisa nghe đây ạ."})


async def test_the_real_composer_turn_carries_the_label_to_the_commit() -> None:
    from app.domain.services.knowledge.composer import GroundedComposer
    from app.domain.services.persona_v2 import (
        LabelledCompanionContextBuilder,
        LabelledGroundedContextBuilder,
    )

    llm = ReplyAndLabelLLM()
    composer = GroundedComposer(
        llm,
        LabelledGroundedContextBuilder(),
        companion_builder=LabelledCompanionContextBuilder(),
    )
    commit = Commit()
    service = AdvancedTurnService(
        Threads(),
        Flow(),
        composer,
        personal=StoredPersonal(_stored()),
        commit=commit,
        lock=Lock(),
        appraisal=TurnAppraisal(EmotionLabeller(llm), ENGINE, FLAGS, 1.0),
    )

    events = await _run(service, _request(COMPANION_MESSAGE))

    assert events[-1].data["status"] == "companion"
    assert commit.calls[0][2]["user_act"] == "rude"
