"""Guild ambient mood: stimulus-only deltas, one shared baseline, additive blend (EMO-006)."""

import time
from uuid import uuid4

import pytest

from app.domain.entities.emotion import EmotionState
from app.domain.services.community.ambient_manager import (
    AMBIENT_CHANNELS,
    MAX_STIMULUS_PER_TURN,
    AmbientMoodManager,
)
from app.domain.services.emotion_engine import EmotionEngine

WEIGHTS = {
    "joy": 0.5,
    "sadness": 0.4,
    "irritation": 0.3,
    "shyness": 0.2,
    "curiosity": 0.5,
    "comfort": 0.5,
}
CALM = {"reaction": "calm_warmth", "user_stance": "neutral", "intensity": 0.3, "variance": 0.0}
HOURS_3_MS = 3 * 3600 * 1000


def _speaker(**channels: float) -> EmotionState:
    return EmotionState(user_id=uuid4(), **channels)


def _baseline_room() -> dict[str, float]:
    return dict(AmbientMoodManager.KUUDERE_BASELINE)


def test_the_delta_sent_to_the_room_ignores_the_speakers_personal_decay() -> None:
    angry_3h_ago = _speaker(irritation=0.95, updated_at=int(time.time() * 1000) - HOURS_3_MS)

    delta = AmbientMoodManager.stimulus_delta(angry_3h_ago, CALM)

    assert delta["irritation"] > -0.1


def test_a_stimulus_is_bounded_per_turn() -> None:
    rude = {"reaction": "guarded_cold", "user_stance": "hostile", "intensity": 1.0, "variance": 0.9}

    delta = AmbientMoodManager.stimulus_delta(_speaker(), rude)

    assert set(delta) == set(AMBIENT_CHANNELS)
    assert all(abs(value) <= MAX_STIMULUS_PER_TURN for value in delta.values())


def test_the_room_and_the_speaker_share_one_baseline() -> None:
    engine_baseline = {name: EmotionEngine.BASELINES[name] for name in AMBIENT_CHANNELS}

    assert engine_baseline == AmbientMoodManager.KUUDERE_BASELINE
    assert engine_baseline == AmbientMoodManager.calculate_decay(None)


def test_an_angry_room_only_tints_a_calm_speaker() -> None:
    room = {**_baseline_room(), "irritation": 0.95}
    speaker = _speaker(irritation=0.0)

    AmbientMoodManager.blend_ambient_into_emotion(speaker, room, WEIGHTS)

    assert speaker.irritation == pytest.approx(0.285)


def test_a_speakers_own_sadness_survives_a_cheerful_room() -> None:
    speaker = _speaker(sadness=0.65)

    AmbientMoodManager.blend_ambient_into_emotion(speaker, _baseline_room(), WEIGHTS)

    assert speaker.sadness == pytest.approx(0.65)


def test_a_lively_room_still_colours_a_speaker_at_baseline() -> None:
    room = {**_baseline_room(), "curiosity": 0.8}
    speaker = _speaker(curiosity=_baseline_room()["curiosity"])

    AmbientMoodManager.blend_ambient_into_emotion(speaker, room, WEIGHTS)

    assert speaker.curiosity == pytest.approx(0.10 + 0.5 * 0.7)


def test_blending_keeps_relational_bonds_and_the_unit_range() -> None:
    speaker = _speaker(trust=0.9, attachment=0.8, joy=0.95)
    room = {**_baseline_room(), "joy": 1.0}

    AmbientMoodManager.blend_ambient_into_emotion(speaker, room, WEIGHTS)

    assert (speaker.trust, speaker.attachment) == (0.9, 0.8)
    assert 0.0 <= speaker.joy <= 1.0
