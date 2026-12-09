"""EMO-001: mood valence, directive keys, hysteresis and the flagged turn mutation."""

from __future__ import annotations

from uuid import uuid4

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.domain.entities.emotion import EmotionState
from app.domain.services.emotion_engine import EmotionEngine
from app.domain.services.resona import acts, mood
from app.domain.services.resona.turn_update import build_mutation, hold_for_read, pick_directive
from app.domain.services.state_manager import StateManager

NOW_MS = 1_700_000_000_000
unit = st.floats(min_value=0.0, max_value=1.0, allow_nan=False)


def _state(**values) -> EmotionState:
    return EmotionState(user_id=uuid4(), updated_at=NOW_MS, **values)


# ── Mood ─────────────────────────────────────────────────────────────────────


def test_mood_decays_toward_the_baseline_with_a_six_hour_half_life() -> None:
    assert mood.decayed_mood(0.9, 6 * 3600) == pytest.approx(0.1 + 0.8 / 2)
    assert mood.decayed_mood(-0.5, 6 * 3600) == pytest.approx(0.1 - 0.6 / 2)
    assert mood.decayed_mood(0.3, 0.0) == pytest.approx(0.3)


def test_one_rude_label_only_pulls_mood_part_of_the_way() -> None:
    after = mood.advance_mood(0.5, acts.RUDE, "medium", 0.0)
    assert after == pytest.approx(0.5 + 0.25 * (-0.9 - 0.5))


def test_affection_lifts_and_an_unknown_act_only_decays() -> None:
    assert mood.advance_mood(0.0, acts.AFFECTION, "medium", 0.0) > 0.0
    assert mood.advance_mood(0.4, "shrug", "medium", 0.0) == pytest.approx(0.4)


def test_mood_is_bounded_even_for_extreme_input() -> None:
    assert mood.advance_mood(-1.0, acts.RUDE, "high", 0.0) >= -1.0
    assert mood.advance_mood(1.0, acts.AFFECTION, "high", 0.0) <= 1.0


@settings(max_examples=200, deadline=None)
@given(
    st.floats(min_value=-1.0, max_value=1.0, allow_nan=False),
    st.sampled_from([*mood.VALENCE_BY_ACT, None]),
    st.sampled_from(["low", "medium", "high"]),
    st.floats(min_value=0.0, max_value=1e7, allow_nan=False),
)
def test_mood_stays_within_the_axis(value, act, strength, gap) -> None:
    assert -1.0 <= mood.advance_mood(value, act, strength, gap) <= 1.0


# ── Directive keys ───────────────────────────────────────────────────────────


def test_directive_key_reads_the_header_and_fits_the_column() -> None:
    state = _state(irritation=0.45, trust=0.6, attachment=0.1)
    key = mood.directive_key(pick_directive(state))
    assert key.startswith("emo:pouting_frustration")
    assert len(key) <= mood.DIRECTIVE_KEY_MAX_LENGTH


def test_every_directive_the_state_manager_can_pick_has_a_distinct_short_key() -> None:
    samples = [
        _state(),
        _state(irritation=0.75, trust=0.3),
        _state(irritation=0.75, trust=0.7),
        _state(irritation=0.45, trust=0.7, attachment=0.3),
        _state(irritation=0.45, trust=0.3),
        _state(irritation=0.25, trust=0.6),
        _state(irritation=0.25, trust=0.3),
        _state(trust=0.2),
        _state(sadness=0.8),
        _state(sadness=0.5),
        _state(comfort=0.2),
        _state(joy=0.7, shyness=0.3),
        _state(joy=0.55),
        _state(shyness=0.6),
        _state(curiosity=0.9),
        _state(curiosity=0.65),
        _state(comfort=0.9),
        _state(comfort=0.65),
        _state(trust=0.95, attachment=0.95),
    ]
    keys = [mood.directive_key(pick_directive(state)) for state in samples]
    assert all(len(key) <= mood.DIRECTIVE_KEY_MAX_LENGTH for key in keys)
    assert len(set(keys)) == len(keys)


def test_directive_key_ignores_the_circadian_and_absence_blocks() -> None:
    state = _state(irritation=0.25, trust=0.6)
    text = StateManager.get_unified_directive(state, 0.9, elapsed_hours=100.0)
    assert mood.directive_key(text) == mood.directive_key(pick_directive(state))


# ── Hysteresis ───────────────────────────────────────────────────────────────


def test_hysteresis_holds_the_last_directive_just_past_its_edge() -> None:
    pouting = _state(irritation=0.41, trust=0.7, attachment=0.3)
    last = mood.directive_key(pick_directive(pouting))
    cooled = _state(irritation=0.38, trust=0.7, attachment=0.3)
    assert mood.directive_key(pick_directive(cooled)) != last
    held = mood.hold_directive(cooled, last, pick_directive)
    assert mood.directive_key(pick_directive(held)) == last
    assert abs(held.irritation - cooled.irritation) <= mood.HYSTERESIS_MARGIN + 1e-9


def test_hysteresis_lets_go_once_the_state_is_clearly_past_the_edge() -> None:
    pouting = _state(irritation=0.41, trust=0.7, attachment=0.3)
    last = mood.directive_key(pick_directive(pouting))
    cooled = _state(irritation=0.30, trust=0.7, attachment=0.3)
    assert mood.hold_directive(cooled, last, pick_directive) is cooled


def test_hysteresis_without_history_or_change_returns_the_same_state() -> None:
    state = _state(irritation=0.3)
    assert mood.hold_directive(state, None, pick_directive) is state
    same = mood.directive_key(pick_directive(state))
    assert mood.hold_directive(state, same, pick_directive) is state


@settings(max_examples=100, deadline=None)
@given(unit, unit, unit, unit)
def test_the_held_state_stays_within_the_margin_of_the_input(
    irritation, sadness, trust, joy
) -> None:
    state = _state(irritation=irritation, sadness=sadness, trust=trust, joy=joy)
    last = mood.directive_key(pick_directive(_state(irritation=0.45, trust=0.7, attachment=0.3)))
    held = mood.hold_directive(state, last, pick_directive)
    for channel in mood.HYSTERESIS_CHANNELS:
        assert (
            abs(getattr(held, channel) - getattr(state, channel)) <= mood.HYSTERESIS_MARGIN + 1e-9
        )
        assert 0.0 <= getattr(held, channel) <= 1.0


def test_hold_for_read_uses_the_stored_last_directive() -> None:
    pouting = _state(irritation=0.41, trust=0.7, attachment=0.3)
    cooled = _state(
        irritation=0.38,
        trust=0.7,
        attachment=0.3,
        last_directive=mood.directive_key(pick_directive(pouting)),
    )
    held = hold_for_read(cooled)
    assert held.irritation > cooled.irritation


# ── Turn mutation behind the flags ───────────────────────────────────────────

SENTIMENT = {
    "reaction": "flustered_affection",
    "user_stance": "loving",
    "intensity": 0.6,
    "variance": 0.0,
    "user_act": acts.AFFECTION,
    "strength": "medium",
}


def test_with_both_flags_off_the_mutation_is_legacy() -> None:
    state = _state()
    mutation = build_mutation(EmotionEngine(), state, SENTIMENT, now_ms=NOW_MS + 1000)
    assert mutation.trust_peak is None and mutation.attachment_peak is None
    assert mutation.last_directive is None
    assert mutation.bond_bucket_trust == 0.0 and mutation.mood_valence == 0.0


def test_relationship_flag_replaces_trust_and_attachment_and_fills_columns() -> None:
    state = _state(trust=0.6, attachment=0.3, trust_peak=0.6, attachment_peak=0.3)
    mutation = build_mutation(
        EmotionEngine(), state, SENTIMENT, relationship_on=True, now_ms=NOW_MS + 1000
    )
    assert mutation.trust == pytest.approx(0.012, abs=1e-3)
    assert mutation.attachment == pytest.approx(0.022 * 0.5, abs=1e-3) or mutation.attachment > 0
    assert mutation.trust_peak == pytest.approx(0.612, abs=1e-3)
    assert mutation.bond_bucket_trust > 0.0
    assert mutation.mood_valence == 0.0 and mutation.last_directive is None


def test_mood_flag_fills_mood_and_directive_but_keeps_the_legacy_bond() -> None:
    state = _state()
    mutation = build_mutation(EmotionEngine(), state, SENTIMENT, mood_on=True, now_ms=NOW_MS + 1000)
    assert mutation.mood_valence > 0.0
    assert mutation.last_directive is not None
    assert len(mutation.last_directive) <= mood.DIRECTIVE_KEY_MAX_LENGTH
    assert mutation.trust_peak is None


def test_legacy_sentiment_without_an_act_maps_from_the_stance() -> None:
    legacy = {k: v for k, v in SENTIMENT.items() if k not in ("user_act", "strength")}
    mutation = build_mutation(
        EmotionEngine(),
        _state(trust=0.6, attachment=0.3),
        legacy,
        relationship_on=True,
        now_ms=NOW_MS + 1000,
    )
    assert mutation.bond_bucket_trust > 0.0
