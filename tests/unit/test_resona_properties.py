"""EMO-001: property tests of the RESONA engine on a fixed clock."""

from __future__ import annotations

import math
from dataclasses import astuple, replace
from uuid import UUID

from hypothesis import given, settings
from hypothesis import strategies as st

from app.domain.entities.emotion import EMOTION_DIMENSIONS, EmotionState
from app.domain.services.emotion_engine import VALID_ARCHETYPES, VALID_STANCES, EmotionEngine
from app.domain.services.resona.turn_update import build_mutation, hold_for_read, pick_directive

NOW_MS = 1_800_000_000_000
USER = UUID(int=7)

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
    updated_at=st.just(NOW_MS),
)
sentiments = st.fixed_dictionaries(
    {
        "reaction": st.sampled_from(sorted(VALID_ARCHETYPES)),
        "user_stance": st.sampled_from(sorted(VALID_STANCES)),
        "intensity": st.floats(min_value=-2.0, max_value=3.0, allow_nan=False),
        "variance": st.floats(min_value=-3.0, max_value=3.0, allow_nan=False),
    }
)
hostile_sentiments = st.fixed_dictionaries(
    {
        "reaction": st.sampled_from(sorted(VALID_ARCHETYPES)),
        "user_stance": st.just("hostile"),
        "intensity": st.floats(min_value=0.0, max_value=1.0),
        "variance": st.floats(min_value=-1.0, max_value=1.0),
    }
)
gaps_ms = st.integers(min_value=0, max_value=400 * 86_400_000)


def _values(state: EmotionState) -> list[float]:
    return [getattr(state, name) for name in EMOTION_DIMENSIONS]


@settings(max_examples=200, deadline=None)
@given(state=states, turns=st.lists(st.tuples(sentiments, gaps_ms), min_size=1, max_size=8))
def test_values_stay_in_the_unit_interval(state, turns) -> None:
    engine, now_ms = EmotionEngine(), NOW_MS
    for sentiment, gap_ms in turns:
        now_ms += gap_ms
        engine.update(state, sentiment_analysis=sentiment, now_ms=now_ms)
        assert all(0.0 <= value <= 1.0 for value in _values(state))


@settings(max_examples=200, deadline=None)
@given(state=states, first=gaps_ms, extra=gaps_ms)
def test_decay_moves_toward_baseline_and_never_overshoots(state, first, extra) -> None:
    earlier = EmotionEngine.decayed(state, NOW_MS + first)
    later = EmotionEngine.decayed(state, NOW_MS + first + extra)
    for name in EMOTION_DIMENSIONS:
        baseline = EmotionEngine.BASELINES[name]
        original = abs(getattr(state, name) - baseline)
        near, far = abs(getattr(earlier, name) - baseline), abs(getattr(later, name) - baseline)
        assert near <= original + 1e-9
        assert far <= near + 1e-9
        assert (getattr(state, name) - baseline) * (getattr(later, name) - baseline) >= -1e-12


@settings(max_examples=300, deadline=None)
@given(state=states, sentiment=hostile_sentiments)
def test_hostile_input_never_raises_trust(state, sentiment) -> None:
    before = state.trust
    EmotionEngine().update(state, sentiment_analysis=sentiment, now_ms=NOW_MS)
    assert state.trust <= before + 1e-12


@settings(max_examples=100, deadline=None)
@given(state=states, sentiment=sentiments, gap_ms=gaps_ms)
def test_same_input_gives_same_output(state, sentiment, gap_ms) -> None:
    engine = EmotionEngine()
    first, second = replace(state), replace(state)
    delta_a = engine.update(first, sentiment_analysis=dict(sentiment), now_ms=NOW_MS + gap_ms)
    delta_b = engine.update(second, sentiment_analysis=dict(sentiment), now_ms=NOW_MS + gap_ms)
    assert astuple(first) == astuple(second)
    assert delta_a == delta_b


flag_sets = st.fixed_dictionaries(
    {
        name: st.booleans()
        for name in (
            "is_positive",
            "is_negative",
            "is_rude",
            "is_neutral",
            "chisa_sad",
            "chisa_happy",
            "chisa_annoyed",
            "chisa_flustered",
        )
    }
)


@settings(max_examples=200, deadline=None)
@given(state=states, flags=flag_sets, gap_ms=gaps_ms)
def test_legacy_flags_also_keep_values_in_the_unit_interval(state, flags, gap_ms) -> None:
    EmotionEngine().update(state, now_ms=NOW_MS + gap_ms, **flags)
    assert all(0.0 <= value <= 1.0 for value in _values(state))


@settings(max_examples=100, deadline=None)
@given(state_a=states, state_b=states, sentiment=sentiments, gap_ms=gaps_ms)
def test_updating_one_owner_never_changes_another(state_a, state_b, sentiment, gap_ms) -> None:
    engine, now_ms = EmotionEngine(), NOW_MS + gap_ms
    state_b = replace(state_b, user_id=UUID(int=8))
    untouched, alone = replace(state_b), replace(state_b)
    alone_delta = engine.update(alone, sentiment_analysis=dict(sentiment), now_ms=now_ms)

    engine.update(state_a, sentiment_analysis=dict(sentiment), now_ms=now_ms)
    build_mutation(engine, state_a, sentiment, relationship_on=True, mood_on=True, now_ms=now_ms)

    assert astuple(state_b) == astuple(untouched)
    after_delta = engine.update(state_b, sentiment_analysis=dict(sentiment), now_ms=now_ms)
    assert after_delta == alone_delta
    assert astuple(state_b) == astuple(alone)


@settings(max_examples=200, deadline=None)
@given(state=states, mood_value=st.floats(-1.0, 1.0), ratio=unit)
def test_directive_selection_is_deterministic(state, mood_value, ratio) -> None:
    state = replace(state, mood_valence=mood_value, negative_ratio=ratio)
    twin = replace(state)
    assert pick_directive(state) == pick_directive(twin)
    assert hold_for_read(state) == hold_for_read(twin)
    assert astuple(state) == astuple(twin)


def test_nan_intensity_never_becomes_full_strength() -> None:
    state = EmotionState(user_id=USER, updated_at=NOW_MS)
    delta = EmotionEngine().update(
        state,
        sentiment_analysis={
            "reaction": "guarded_cold",
            "user_stance": "hostile",
            "intensity": math.nan,
            "variance": 0.0,
        },
        now_ms=NOW_MS,
    )
    assert delta.intensity != 1.0
