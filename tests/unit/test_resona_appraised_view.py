"""EMO-002, EMO-003, EMO-009: the in-memory preview of a turn's labels, never persisted."""

from __future__ import annotations

from dataclasses import replace
from uuid import UUID

from hypothesis import given, settings
from hypothesis import strategies as st

from app.domain.entities.emotion import EMOTION_DIMENSIONS, EmotionState
from app.domain.services.emotion_engine import EmotionEngine
from app.domain.services.resona.acts import Strength, UserAct
from app.domain.services.resona.turn_update import (
    ResonaFlags,
    appraised_view,
    build_mutation,
    pick_directive,
    read_state,
)
from app.domain.services.state_manager import StateManager
from tests.sim.resona_v3_sim import apply_mutation as repository_twin

HOUR_MS = 3_600_000
NOW = 1_800_000_000_000
USER = UUID(int=21)
ENGINE = EmotionEngine()
FLAGS = ResonaFlags(decay_on_read=True, relationship_on=True, mood_on=True)
RUDE = {"user_act": "rude", "strength": "high"}
REUNION_FIRST = "[GẶP LẠI SAU"


def _stored(**overrides: float) -> EmotionState:
    defaults = {"trust": 0.8, "attachment": 0.6, "updated_at": NOW - HOUR_MS}
    return EmotionState(user_id=USER, **{**defaults, **overrides})


def _next_turn_read(stored: EmotionState, sentiment: dict, now: int) -> EmotionState:
    """What the following turn reads once this turn's labels are committed."""
    working = replace(stored)
    mutation = build_mutation(
        ENGINE,
        working,
        sentiment,
        relationship_on=True,
        mood_on=True,
        appraisal_on=True,
        now_ms=now,
    )
    committed = repository_twin(stored, mutation, working.updated_at)
    return read_state(ENGINE, committed, FLAGS, now)


def _same_state(left: EmotionState, right: EmotionState) -> bool:
    keys = [*EMOTION_DIMENSIONS, "mood_valence", "last_directive", "reunion_messages"]
    return all(getattr(left, key) == getattr(right, key) for key in keys)


def test_the_preview_equals_what_the_next_turn_reads_after_the_commit() -> None:
    stored = _stored()

    preview = appraised_view(ENGINE, stored, RUDE, FLAGS, now_ms=NOW)

    assert _same_state(preview, _next_turn_read(stored, RUDE, NOW))
    assert pick_directive(preview) == pick_directive(_next_turn_read(stored, RUDE, NOW))


def test_the_preview_keeps_the_stored_updated_at_so_the_reunion_greeting_survives() -> None:
    stored = _stored(updated_at=NOW - 72 * HOUR_MS)

    preview = appraised_view(ENGINE, stored, RUDE, FLAGS, now_ms=NOW)

    assert preview.updated_at == stored.updated_at
    assert preview.reunion_messages == 1
    greeting = StateManager.get_unified_directive(preview, preview.attachment, 72.0, None)
    assert REUNION_FIRST in greeting
    stamped = replace(preview, updated_at=NOW)
    assert REUNION_FIRST not in StateManager.get_unified_directive(stamped, 0.6, 0.0, None)


def test_without_labels_the_preview_is_exactly_the_state_read_today() -> None:
    stored = _stored()
    expected = read_state(ENGINE, stored, FLAGS, NOW)

    for sentiment in (None, {}, {"user_act": "flirt"}, {"strength": "high"}):
        assert appraised_view(ENGINE, stored, sentiment, FLAGS, now_ms=NOW) == expected


def test_the_preview_never_changes_the_stored_state() -> None:
    stored = _stored()
    before = replace(stored)

    appraised_view(ENGINE, stored, RUDE, FLAGS, now_ms=NOW)

    assert stored == before


def test_an_insult_shows_in_the_prompt_state_of_the_same_turn() -> None:
    stored = _stored(trust=0.9, attachment=0.8)

    preview = appraised_view(ENGINE, stored, RUDE, FLAGS, now_ms=NOW)

    assert preview.irritation > read_state(ENGINE, stored, FLAGS, NOW).irritation
    assert pick_directive(preview) != pick_directive(read_state(ENGINE, stored, FLAGS, NOW))


def test_the_message_reaches_the_appraisal_for_crisis_wording() -> None:
    stored = _stored()

    plain = appraised_view(ENGINE, stored, RUDE, FLAGS, now_ms=NOW, message="hôm nay trời đẹp")
    crisis = appraised_view(ENGINE, stored, RUDE, FLAGS, now_ms=NOW, message="mình chán sống quá")

    assert crisis != plain


unit = st.floats(min_value=0.0, max_value=1.0, allow_nan=False)
states = st.builds(
    EmotionState,
    user_id=st.just(USER),
    joy=unit,
    sadness=unit,
    trust=unit,
    attachment=unit,
    irritation=unit,
    shyness=unit,
    curiosity=unit,
    comfort=unit,
    updated_at=st.integers(min_value=NOW - 400 * 24 * HOUR_MS, max_value=NOW),
)
labels = st.builds(
    lambda act, strength: {"user_act": act.value, "strength": strength.value},
    st.sampled_from(list(UserAct)),
    st.sampled_from(list(Strength)),
)


@settings(max_examples=150, deadline=None)
@given(stored=states, sentiment=labels)
def test_the_preview_stays_in_range_and_is_deterministic(stored, sentiment) -> None:
    first = appraised_view(ENGINE, stored, sentiment, FLAGS, now_ms=NOW)
    second = appraised_view(ENGINE, stored, sentiment, FLAGS, now_ms=NOW)

    assert first == second
    assert all(0.0 <= getattr(first, name) <= 1.0 for name in EMOTION_DIMENSIONS)
    assert -1.0 <= first.mood_valence <= 1.0
    assert first.updated_at == stored.updated_at
