"""EMO-001/002: deterministic appraisal of user acts (design 4.3, P3.2)."""

from __future__ import annotations

from uuid import UUID

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.domain.entities.emotion import EmotionState
from app.domain.services.emotion_engine import VALID_ARCHETYPES, VALID_STANCES
from app.domain.services.resona import relationship
from app.domain.services.resona.appraisal import (
    ATTACHMENT_DELTA_CAP,
    CHANNEL_DELTA_CAP,
    HOSTILE_ACTS,
    MOOD_CHANNELS,
    TRUST_DELTA_CAP,
    Strength,
    UserAct,
    appraise,
    legacy_labels,
)

USER = UUID(int=11)
unit = st.floats(min_value=0.0, max_value=1.0, allow_nan=False)
signed_unit = st.floats(min_value=-1.0, max_value=1.0, allow_nan=False)
acts = st.sampled_from(list(UserAct))
hostile_acts = st.sampled_from(sorted(HOSTILE_ACTS, key=str))
strengths = st.sampled_from(list(Strength))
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
    negative_ratio=unit,
    mood_valence=signed_unit,
)


def _state(**overrides: float) -> EmotionState:
    """The design 4.3 example state: T4/A3, irritation 0, mood +0.2."""
    base = {"trust": 0.80, "attachment": 0.60, "irritation": 0.0, "mood_valence": 0.2}
    return EmotionState(user_id=USER, **{**base, **overrides})


def test_vent_about_others_is_care_and_never_counted_as_rude() -> None:
    delta = appraise(_state(), UserAct.VENT_OTHER, Strength.MEDIUM)

    assert delta.reaction == "melancholic_care"
    assert delta.sadness > 0
    assert delta.comfort > 0
    trust_gain, attachment_gain = relationship.BOND_GAINS[UserAct.VENT_OTHER]
    assert delta.trust == pytest.approx(trust_gain)
    assert delta.attachment == pytest.approx(attachment_gain)


def test_lone_rude_message_barely_costs_trust_but_irritation_rises_at_once() -> None:
    delta = appraise(_state(negative_ratio=0.0), UserAct.RUDE, Strength.MEDIUM)

    assert delta.reaction == "guarded_cold"
    assert delta.trust == pytest.approx(-0.008)
    assert delta.irritation > 0


def test_repeated_strong_rudeness_costs_trust_sharply() -> None:
    state = _state(negative_ratio=0.5, irritation=0.55)

    delta = appraise(state, UserAct.RUDE, Strength.HIGH)

    assert delta.reaction == "guarded_cold"
    assert delta.trust == pytest.approx(-0.11, abs=0.01)


@pytest.mark.parametrize(
    ("overrides", "act", "strength", "reaction"),
    [
        ({"trust": 0.30}, UserAct.AFFECTION, Strength.MEDIUM, "calm_warmth"),
        ({"trust": 0.35}, UserAct.AFFECTION, Strength.MEDIUM, "flustered_affection"),
        ({"trust": 0.30}, UserAct.TEASE, Strength.MEDIUM, "playful_pout"),
        ({"mood_valence": -0.4}, UserAct.TEASE, Strength.MEDIUM, "playful_pout"),
        ({"attachment": 0.30}, UserAct.TEASE, Strength.MEDIUM, "playful_pout"),
        ({"attachment": 0.60}, UserAct.TEASE, Strength.MEDIUM, "flustered_affection"),
        ({"trust": 0.80}, UserAct.RUDE, Strength.LOW, "playful_pout"),
        ({"trust": 0.80}, UserAct.RUDE, Strength.MEDIUM, "guarded_cold"),
        ({"trust": 0.70}, UserAct.RUDE, Strength.LOW, "guarded_cold"),
        ({"trust": 0.80, "negative_ratio": 0.5}, UserAct.RUDE, Strength.LOW, "guarded_cold"),
        ({}, UserAct.CONFIDE_SAD, Strength.MEDIUM, "melancholic_care"),
        ({}, UserAct.VENT_OTHER, Strength.MEDIUM, "melancholic_care"),
        ({}, UserAct.GOOD_NEWS, Strength.MEDIUM, "cheerful_joy"),
        ({"irritation": 0.5}, UserAct.APOLOGY, Strength.MEDIUM, "calm_warmth"),
        ({}, UserAct.CHITCHAT, Strength.MEDIUM, "calm_warmth"),
        ({}, UserAct.LORE_QUESTION, Strength.MEDIUM, "neutral"),
        ({}, UserAct.BOUNDARY_PUSH, Strength.HIGH, "guarded_cold"),
    ],
)
def test_archetype_follows_the_design_table(
    overrides: dict[str, float], act: UserAct, strength: Strength, reaction: str
) -> None:
    assert appraise(_state(**overrides), act, strength).reaction == reaction


def test_guarded_tease_raises_irritation_more_than_a_trusted_one() -> None:
    guarded = appraise(_state(trust=0.30, attachment=0.30), UserAct.TEASE, Strength.MEDIUM)
    trusted = appraise(_state(trust=0.80, attachment=0.30), UserAct.TEASE, Strength.MEDIUM)

    assert guarded.irritation == pytest.approx(trusted.irritation * 1.5)


def test_apology_halves_irritation_and_repairs_trust() -> None:
    delta = appraise(_state(irritation=0.6), UserAct.APOLOGY, Strength.MEDIUM)

    assert delta.irritation < -0.2
    assert delta.trust > 0.04


def test_apology_without_irritation_is_a_plain_neutral_turn() -> None:
    delta = appraise(_state(irritation=0.0), UserAct.APOLOGY, Strength.MEDIUM)

    assert delta.trust == pytest.approx(relationship.BOND_GAINS[UserAct.APOLOGY][0])


def test_boundary_push_is_capped_at_medium_strength() -> None:
    high = appraise(_state(), UserAct.BOUNDARY_PUSH, Strength.HIGH)
    medium = appraise(_state(), UserAct.BOUNDARY_PUSH, Strength.MEDIUM)

    assert high == medium


def test_lore_questions_stop_building_the_bond_past_the_neutral_cap() -> None:
    delta = appraise(_state(trust=0.70), UserAct.LORE_QUESTION, Strength.MEDIUM)

    assert (delta.trust, delta.attachment) == (0.0, 0.0)


def test_attachment_waits_for_trust() -> None:
    delta = appraise(_state(trust=0.30), UserAct.AFFECTION, Strength.MEDIUM)

    gain = relationship.BOND_GAINS[UserAct.AFFECTION][1]
    assert delta.attachment == pytest.approx(gain * 0.30 / relationship.ATTACHMENT_TRUST_REFERENCE)


@pytest.mark.parametrize("act", [UserAct.RUDE, UserAct.CHITCHAT, UserAct.LORE_QUESTION])
def test_crisis_message_forces_the_comfort_path(act: UserAct) -> None:
    forced = appraise(_state(), act, Strength.LOW, message="mình chán sống quá")
    expected = appraise(_state(), UserAct.CONFIDE_SAD, Strength.HIGH)

    assert forced == expected
    assert forced.reaction == "melancholic_care"
    assert forced.trust > 0


def test_non_crisis_message_does_not_change_the_label() -> None:
    plain = appraise(_state(), UserAct.RUDE, Strength.LOW)

    assert appraise(_state(), UserAct.RUDE, Strength.LOW, message="hôm nay trời đẹp") == plain


@pytest.mark.parametrize("act", list(UserAct))
def test_every_act_maps_to_a_valid_legacy_pair(act: UserAct) -> None:
    reaction, stance = legacy_labels(act)

    assert reaction in VALID_ARCHETYPES
    assert stance in VALID_STANCES
    assert (stance == "hostile") == (act in HOSTILE_ACTS)


@given(states, hostile_acts, strengths)
def test_hostile_acts_never_raise_trust(
    state: EmotionState, act: UserAct, strength: Strength
) -> None:
    delta = appraise(state, act, strength)

    assert delta.trust <= 0.0
    assert delta.attachment <= 0.0


@given(states, acts, strengths)
def test_deltas_stay_within_the_per_turn_caps_and_the_unit_range(
    state: EmotionState, act: UserAct, strength: Strength
) -> None:
    delta = appraise(state, act, strength)

    for channel in MOOD_CHANNELS:
        assert abs(getattr(delta, channel)) <= CHANNEL_DELTA_CAP
        assert 0.0 <= getattr(state, channel) + getattr(delta, channel) <= 1.0
    assert abs(delta.trust) <= TRUST_DELTA_CAP
    assert abs(delta.attachment) <= ATTACHMENT_DELTA_CAP


@given(states, acts, strengths)
def test_same_input_gives_same_output(
    state: EmotionState, act: UserAct, strength: Strength
) -> None:
    assert appraise(state, act, strength) == appraise(state, act, strength)


@given(states, acts, strengths)
def test_appraisal_does_not_mutate_the_state(
    state: EmotionState, act: UserAct, strength: Strength
) -> None:
    before = state.values()

    appraise(state, act, strength)

    assert state.values() == before


@pytest.mark.parametrize("strength", list(Strength))
def test_appraisal_and_the_relationship_layer_share_one_bond_pace(strength: Strength) -> None:
    state = _state()
    delta = appraise(state, UserAct.AFFECTION, strength)
    bond = relationship.advance_bond(
        relationship.bond_from_state(state),
        relationship.BondEvent(UserAct.AFFECTION, strength),
        0.0,
    )

    assert delta.trust == pytest.approx(bond.trust - state.trust)
