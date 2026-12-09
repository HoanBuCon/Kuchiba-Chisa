"""EMO-001, EMO-002: RESONA_V3_APPRAISAL feeds user_act and strength into the turn's emotion."""

from __future__ import annotations

import time
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest

from app.domain.entities.emotion import EMOTION_DIMENSIONS, EmotionState
from app.domain.interfaces.llm_provider import LLMCallBudget, LLMResponse
from app.domain.interfaces.observability import (
    CounterSignal,
    NoopOperationalTelemetry,
    TelemetryDimensions,
)
from app.domain.models.thread import TurnRecord
from app.domain.services.community.ambient_manager import AmbientMoodManager
from app.domain.services.emotion_engine import EmotionEngine
from app.domain.services.knowledge.composer import GroundedComposer
from app.domain.services.persona_v2 import (
    UserActCompanionContextBuilder,
    UserActGroundedContextBuilder,
)
from app.domain.services.resona import appraisal
from app.domain.services.resona.acts import Strength, UserAct
from app.domain.services.resona.turn_update import build_mutation
from app.infrastructure.database.repositories import turn_commit as turn_commit_module
from app.infrastructure.database.repositories.turn_commit import PostgresTurnCommit

USER = UUID("00000000-0000-0000-0000-000000000043")
NOW = 1_800_000_000_000
LEGACY = {
    "reaction": "guarded_cold",
    "user_stance": "hostile",
    "intensity": 0.9,
    "variance": -0.8,
}


def _state(**values) -> EmotionState:
    defaults = {"trust": 0.6, "attachment": 0.3, "trust_peak": 0.6, "attachment_peak": 0.3}
    return EmotionState(user_id=USER, **({"updated_at": NOW} | defaults | values))


def _mutation(sentiment, state=None, **kwargs):
    state = state or _state()
    return state, build_mutation(
        EmotionEngine(), state, sentiment, now_ms=NOW, **kwargs
    )


def _fields(mutation) -> dict[str, float]:
    return {name: getattr(mutation, name) for name in EMOTION_DIMENSIONS}


def test_flag_off_still_reads_the_legacy_matrix_even_when_an_act_is_present() -> None:
    sentiment = {**LEGACY, "user_act": "affection", "strength": "low"}

    _, flag_off = _mutation(sentiment)
    expected = EmotionEngine().update(_state(), sentiment_analysis=sentiment, now_ms=NOW)

    assert _fields(flag_off) == {name: getattr(expected, name) for name in EMOTION_DIMENSIONS}


def test_flag_on_derives_the_delta_from_the_act_with_the_appraisal_module() -> None:
    state, mutation = _mutation(
        {"user_act": "affection", "strength": "high"}, appraisal_on=True
    )
    stimulus = appraisal.appraise(_state(), UserAct.AFFECTION, Strength.HIGH)

    assert mutation.shyness == pytest.approx(stimulus.shyness)
    assert mutation.trust == pytest.approx(stimulus.trust)
    assert state.shyness == pytest.approx(0.0 + stimulus.shyness)
    assert state.updated_at == NOW


def test_flag_on_ignores_legacy_fields_a_model_might_still_send() -> None:
    sentiment = {**LEGACY, "user_act": "good_news", "strength": "medium"}
    _, mutation = _mutation(sentiment, appraisal_on=True)

    assert mutation.joy > 0.0
    assert mutation.irritation == 0.0


@pytest.mark.parametrize("act", ["rude", "boundary_push"])
def test_a_hostile_act_never_raises_trust(act) -> None:
    _, mutation = _mutation({"user_act": act, "strength": "high"}, appraisal_on=True)

    assert mutation.trust <= 0.0


@pytest.mark.parametrize(
    "sentiment",
    [
        {},
        {"strength": "high"},
        {"user_act": "flirt", "strength": "high"},
        {"user_act": None, "strength": "high"},
        {"user_act": ["rude"], "strength": "high"},
        {"user_act": 7},
        LEGACY,
    ],
)
def test_an_unreadable_act_changes_nothing_and_does_not_crash(sentiment) -> None:
    state, mutation = _mutation(
        sentiment, appraisal_on=True, relationship_on=True, mood_on=True
    )

    assert all(value == pytest.approx(0.0) for value in _fields(mutation).values())
    assert mutation.mood_valence == pytest.approx(0.0)
    assert mutation.negative_ratio == pytest.approx(0.0)
    assert state.trust == pytest.approx(0.6)


def test_a_missing_strength_falls_back_to_medium() -> None:
    _, bare = _mutation({"user_act": "tease"}, appraisal_on=True)
    _, medium = _mutation({"user_act": "tease", "strength": "medium"}, appraisal_on=True)

    assert _fields(bare) == _fields(medium)


def test_elapsed_time_still_decays_before_the_stimulus() -> None:
    state = _state(irritation=0.9)
    state.updated_at = NOW - 3 * 3600 * 1000

    _, mutation = _mutation({"user_act": "chitchat", "strength": "low"}, state, appraisal_on=True)

    assert mutation.irritation < -0.2


def test_the_relationship_and_mood_layers_receive_the_act() -> None:
    _, kind = _mutation(
        {"user_act": "confide_sad", "strength": "medium"},
        appraisal_on=True,
        relationship_on=True,
        mood_on=True,
    )
    _, rude = _mutation(
        {"user_act": "rude", "strength": "high"},
        appraisal_on=True,
        relationship_on=True,
        mood_on=True,
    )

    assert kind.trust > 0.0 and kind.attachment > 0.0 and kind.trust_peak is not None
    assert rude.trust < 0.0
    assert rude.negative_ratio > 0.0
    assert rude.mood_valence < 0.0
    assert kind.last_directive and rude.last_directive


def test_crisis_wording_in_the_message_reads_as_a_sad_confidence() -> None:
    sentiment = {"user_act": "chitchat", "strength": "low"}

    _, plain = _mutation(sentiment, appraisal_on=True, message="hôm nay trời đẹp")
    _, crisis = _mutation(sentiment, appraisal_on=True, message="em thấy muốn chết quá")

    assert crisis.sadness > plain.sadness
    assert crisis.comfort >= plain.comfort


def test_the_community_room_is_fed_by_the_act_when_there_is_no_legacy_reaction() -> None:
    before = _state()

    rude = AmbientMoodManager.stimulus_delta(before, {"user_act": "rude", "strength": "high"})
    unreadable = AmbientMoodManager.stimulus_delta(before, {"user_act": "flirt"})

    assert rude["irritation"] > 0.0
    assert all(value == 0.0 for value in unreadable.values())


class _Telemetry(NoopOperationalTelemetry):
    def __init__(self) -> None:
        self.counted: list[tuple[CounterSignal, TelemetryDimensions]] = []

    def count(self, signal, dimensions, amount: int = 1) -> None:
        self.counted.append((signal, dimensions))


def _record(question: str) -> TurnRecord:
    return TurnRecord(
        thread_id=uuid4(),
        turn_id=uuid4(),
        question=question,
        answer="Dạ Senpai.",
        mode_requested=None,
        mode_effective=None,
        lane="companion",
        status="companion",
    )


async def _turn_through_the_gateway(monkeypatch, parsed, question, *, appraisal_on=True):
    class Gateway:
        def __init__(self) -> None:
            self.prompts = []

        async def generate(self, prompt):
            self.prompts.append(prompt)
            return LLMResponse(raw_content="{}", parsed=parsed)

    gateway = Gateway()
    composer = GroundedComposer(
        gateway, UserActGroundedContextBuilder(), companion_builder=UserActCompanionContextBuilder()
    )
    answer = await composer.compose_companion(
        question,
        emotion=_state(),
        history=[],
        memories=[],
        summary=None,
        budget=LLMCallBudget(max_calls=2),
    )
    stored = _state(updated_at=int(time.time() * 1000))
    repository = MagicMock(
        get_emotion_state=AsyncMock(return_value=stored), apply_mutation=AsyncMock()
    )

    class _Session:
        async def execute(self, statement):
            return SimpleNamespace(rowcount=1)

        async def commit(self) -> None:
            return None

    @asynccontextmanager
    async def sessions():
        yield _Session()

    monkeypatch.setattr(turn_commit_module, "turn_insert", lambda record: record)
    monkeypatch.setattr(turn_commit_module, "SqlAlchemyEmotionRepository", lambda _: repository)
    telemetry = _Telemetry()
    commit = PostgresTurnCommit(
        sessions,
        telemetry=telemetry,
        relationship=True,
        mood=True,
        appraisal=appraisal_on,
    )
    await commit.commit(_record(question), "owner", answer.sentiment)
    return gateway, repository.apply_mutation.await_args.args[1], telemetry


async def test_a_turn_commit_applies_the_models_act_end_to_end(monkeypatch) -> None:
    parsed = {
        "response": "Dạ Senpai, em thấy mệt thật đó.",
        "sentiment": {"user_act": "confide_sad", "strength": "high"},
    }

    gateway, mutation, telemetry = await _turn_through_the_gateway(
        monkeypatch, parsed, "Hôm nay anh mệt lắm"
    )

    sentiment_schema = gateway.prompts[0].response_schema["properties"]["sentiment"]
    assert set(sentiment_schema["properties"]) == {"user_act", "strength"}
    assert mutation.sadness > 0.0 and mutation.comfort > 0.0
    assert mutation.trust > 0.0 and mutation.trust_peak is not None
    labels = {
        (dims.field, dims.value)
        for signal, dims in telemetry.counted
        if signal is CounterSignal.RESONA_SENTIMENT_LABEL
    }
    assert {("user_act", "confide_sad"), ("strength", "high")} <= labels


async def test_a_crisis_message_reaches_the_override_through_the_commit(monkeypatch) -> None:
    parsed = {"response": "Dạ.", "sentiment": {"user_act": "chitchat", "strength": "low"}}

    _, mutation, _ = await _turn_through_the_gateway(monkeypatch, parsed, "anh muốn chết")

    assert mutation.sadness > 0.2


async def test_an_invalid_act_commits_without_moving_emotion_and_counts_invalid(
    monkeypatch,
) -> None:
    parsed = {"response": "Dạ.", "sentiment": {"user_act": "flirt", "strength": "high"}}

    _, mutation, telemetry = await _turn_through_the_gateway(monkeypatch, parsed, "hi")

    assert all(value == pytest.approx(0.0) for value in _fields(mutation).values())
    assert any(
        signal is CounterSignal.RESONA_SENTIMENT_INVALID and dims.field == "user_act"
        for signal, dims in telemetry.counted
    )
    assert all(dims.value is None or dims.value != "flirt" for _, dims in telemetry.counted)


async def test_flag_off_commit_keeps_the_legacy_engine_path(monkeypatch) -> None:
    parsed = {"response": "Dạ.", "sentiment": LEGACY}

    _, mutation, _ = await _turn_through_the_gateway(
        monkeypatch, parsed, "hi", appraisal_on=False
    )

    assert mutation.irritation > 0.0
