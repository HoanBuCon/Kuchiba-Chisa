"""The room note must name a mood the room can reach, so Chisa reflects it (EMO-006, CONV-005)."""

from uuid import uuid4

import pytest

from app.domain.entities.emotion import EmotionState
from app.domain.services.community.ambient_manager import (
    AMBIENT_CHANNELS,
    LEGACY_LEVELS,
    MAX_STIMULUS_PER_TURN,
    AmbientMoodManager,
)

SHIFT = AmbientMoodManager.SHIFT_LEVELS
BASELINE = AmbientMoodManager.KUUDERE_BASELINE
LORE_QUESTION = {"user_act": "lore_question", "strength": "medium"}
CHITCHAT = {"user_act": "chitchat", "strength": "low"}


def _mood(note: str) -> str:
    """The sentence naming the mood, without the channel figures that follow it."""
    return note.split(" (")[0]


CALM = _mood(AmbientMoodManager.describe_ambient_mood(dict(BASELINE)))
LIVELY = _mood(AmbientMoodManager.describe_ambient_mood({**BASELINE, "curiosity": 0.9}))


def _room_after(labels: list[dict[str, str]], gain: float) -> dict[str, float]:
    """The room store after these labelled turns, as the community store adds them."""
    room = dict(BASELINE)
    for label in labels:
        delta = AmbientMoodManager.stimulus_delta(EmotionState(user_id=uuid4()), label, gain)
        room = {name: max(0.0, min(1.0, room[name] + delta[name])) for name in AMBIENT_CHANNELS}
    return room


def test_the_legacy_levels_keep_their_absolute_values() -> None:
    assert (LEGACY_LEVELS.joy, LEGACY_LEVELS.curiosity, LEGACY_LEVELS.comfort) == (0.5, 0.5, 0.6)
    assert (LEGACY_LEVELS.irritation_high, LEGACY_LEVELS.sadness) == (0.4, 0.4)


@pytest.mark.parametrize("curiosity", [0.0, 0.2, 0.35, 0.5, 0.9])
def test_the_default_note_is_the_legacy_note(curiosity: float) -> None:
    room = {**BASELINE, "curiosity": curiosity}

    default = AmbientMoodManager.describe_ambient_mood(room)

    assert default == AmbientMoodManager.describe_ambient_mood(room, LEGACY_LEVELS)


def test_the_legacy_note_calls_a_room_that_asked_two_questions_calm() -> None:
    room = _room_after([LORE_QUESTION, LORE_QUESTION], gain=1.0)

    assert _mood(AmbientMoodManager.describe_ambient_mood(room, LEGACY_LEVELS)) == CALM


def test_a_lively_room_is_named_once_a_couple_of_turns_have_moved_it() -> None:
    room = _room_after([LORE_QUESTION, LORE_QUESTION], gain=1.5)

    assert _mood(AmbientMoodManager.describe_ambient_mood(room, SHIFT)) == LIVELY


def test_a_room_at_rest_stays_calm_under_the_shift_levels() -> None:
    assert _mood(AmbientMoodManager.describe_ambient_mood(dict(BASELINE), SHIFT)) == CALM


def test_one_light_turn_does_not_make_the_room_lively() -> None:
    room = _room_after([CHITCHAT], gain=1.5)

    assert _mood(AmbientMoodManager.describe_ambient_mood(room, SHIFT)) == CALM


def test_the_tense_room_levels_do_not_move() -> None:
    tense = {**BASELINE, "irritation": 0.5}

    shifted = AmbientMoodManager.describe_ambient_mood(tense, SHIFT)

    assert shifted == AmbientMoodManager.describe_ambient_mood(tense, LEGACY_LEVELS)


def test_the_gain_scales_a_stimulus_and_the_per_turn_bound_still_holds() -> None:
    speaker = EmotionState(user_id=uuid4())
    plain = AmbientMoodManager.stimulus_delta(speaker, LORE_QUESTION)
    boosted = AmbientMoodManager.stimulus_delta(speaker, LORE_QUESTION, 1.5)
    rude = AmbientMoodManager.stimulus_delta(speaker, {"user_act": "rude", "strength": "high"}, 3.0)

    assert boosted["curiosity"] == pytest.approx(plain["curiosity"] * 1.5)
    assert all(abs(value) <= MAX_STIMULUS_PER_TURN for value in rude.values())


def test_the_default_gain_is_the_v1_pace() -> None:
    speaker = EmotionState(user_id=uuid4())

    default = AmbientMoodManager.stimulus_delta(speaker, LORE_QUESTION)

    assert default == AmbientMoodManager.stimulus_delta(speaker, LORE_QUESTION, 1.0)
