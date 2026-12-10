"""EMO-001, EMO-008: pure relationship rules (bucket, negative ratio, ceiling, absence)."""

from __future__ import annotations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.domain.services.resona import acts
from app.domain.services.resona.relationship import (
    ABSENCE_GRACE_SEC,
    BUCKET_CAPACITY_TRUST,
    BUCKET_HALF_LIFE_SEC,
    GAIN_STRENGTH_FACTORS,
    NEUTRAL_CEILING,
    SECONDS_PER_DAY,
    TURN_CAP_ATTACHMENT,
    TURN_CAP_TRUST,
    BondEvent,
    BondState,
    advance_bond,
    attachment_floor,
    decay_bond,
    elapsed_seconds,
    negative_ratio_factor,
    trust_floor,
)

ALL_ACTS = [
    acts.LORE_QUESTION,
    acts.CHITCHAT,
    acts.TEASE,
    acts.AFFECTION,
    acts.CONFIDE_SAD,
    acts.VENT_OTHER,
    acts.GOOD_NEWS,
    acts.APOLOGY,
    acts.RUDE,
    acts.BOUNDARY_PUSH,
]
SPAM_TURNS = 60
unit = st.floats(min_value=0.0, max_value=1.0, allow_nan=False)
bonds = st.builds(
    BondState,
    trust=unit,
    attachment=unit,
    trust_peak=unit,
    attachment_peak=unit,
    bucket_trust=st.floats(min_value=0.0, max_value=0.2, allow_nan=False),
    bucket_attachment=st.floats(min_value=0.0, max_value=0.3, allow_nan=False),
    negative_ratio=unit,
)
events = st.builds(
    BondEvent,
    act=st.sampled_from([*ALL_ACTS, None, "unknown"]),
    strength=st.sampled_from(["low", "medium", "high", "weird"]),
    irritation=unit,
)
elapsed = st.floats(min_value=0.0, max_value=400 * SECONDS_PER_DAY, allow_nan=False)


def _bond(**values: float) -> BondState:
    return BondState(**values)


# ── Gain and bucket ──────────────────────────────────────────────────────────


def test_affection_raises_trust_and_attachment() -> None:
    after = advance_bond(_bond(trust=0.6, attachment=0.3), BondEvent(acts.AFFECTION, "medium"), 0)
    assert after.trust == pytest.approx(0.6 + 0.0048)
    assert after.attachment == pytest.approx(0.3 + 0.0088)


def test_strength_scales_the_gain() -> None:
    low = advance_bond(_bond(trust=0.6), BondEvent(acts.TEASE, "low"), 0)
    high = advance_bond(_bond(trust=0.6), BondEvent(acts.TEASE, "high"), 0)
    assert high.trust - 0.6 == pytest.approx(0.0032 * GAIN_STRENGTH_FACTORS["high"])
    assert low.trust - 0.6 == pytest.approx(0.0032 * GAIN_STRENGTH_FACTORS["low"])


def test_a_heartfelt_turn_is_worth_several_faint_ones() -> None:
    faint = advance_bond(_bond(trust=0.6), BondEvent(acts.CHITCHAT, "low"), 0)
    heartfelt = advance_bond(_bond(trust=0.6), BondEvent(acts.AFFECTION, "high"), 0)
    assert (heartfelt.trust - 0.6) >= 5 * (faint.trust - 0.6)
    assert (heartfelt.attachment - 0) >= 5 * (faint.attachment - 0)


def test_a_full_bucket_blocks_further_gain() -> None:
    full = _bond(trust=0.6, bucket_trust=BUCKET_CAPACITY_TRUST)
    assert advance_bond(full, BondEvent(acts.AFFECTION, "high"), 0).trust == pytest.approx(0.6)


def test_the_bucket_forgets_within_a_sitting_or_two() -> None:
    leaked = decay_bond(_bond(bucket_trust=0.04, bucket_attachment=0.08), BUCKET_HALF_LIFE_SEC)
    assert leaked.bucket_trust == pytest.approx(0.02)
    assert leaked.bucket_attachment == pytest.approx(0.04)
    assert BUCKET_HALF_LIFE_SEC <= 2 * 3600


def test_one_sitting_of_spam_is_damped_by_the_bucket() -> None:
    bond = _bond(trust=0.6, attachment=0.4)
    event = BondEvent(acts.AFFECTION, "high")
    single = advance_bond(bond, event, 0).attachment - bond.attachment
    for _ in range(SPAM_TURNS):
        bond = advance_bond(bond, event, 0)
    assert bond.attachment - 0.4 < 0.5 * SPAM_TURNS * single


def test_attachment_gain_waits_for_trust() -> None:
    trusting = advance_bond(_bond(trust=0.6), BondEvent(acts.AFFECTION, "medium"), 0)
    wary = advance_bond(_bond(trust=0.3), BondEvent(acts.AFFECTION, "medium"), 0)
    assert wary.attachment == pytest.approx(trusting.attachment * 0.5)


def test_pure_questions_stop_at_the_ceiling_for_each_dimension() -> None:
    event = BondEvent(acts.LORE_QUESTION, "high")
    capped = advance_bond(_bond(trust=NEUTRAL_CEILING, attachment=0.3), event, 0)
    assert capped.trust == pytest.approx(NEUTRAL_CEILING)
    assert capped.attachment > 0.3
    chat = advance_bond(_bond(trust=NEUTRAL_CEILING), BondEvent(acts.CHITCHAT, "high"), 0)
    assert chat.trust > NEUTRAL_CEILING


# ── Penalties ────────────────────────────────────────────────────────────────


def test_negative_ratio_factor_is_clamped() -> None:
    assert negative_ratio_factor(0.0) == pytest.approx(0.2)
    assert negative_ratio_factor(0.175) == pytest.approx(0.5)
    assert negative_ratio_factor(0.9) == pytest.approx(1.0)


def test_a_lone_rude_turn_matches_the_design_example() -> None:
    after = advance_bond(_bond(trust=0.8, attachment=0.5), BondEvent(acts.RUDE, "medium"), 0)
    assert 0.8 - after.trust == pytest.approx(0.008)


def test_irritation_escalates_the_penalty() -> None:
    calm = advance_bond(
        _bond(trust=0.8, negative_ratio=0.35), BondEvent(acts.RUDE, "medium", 0.0), 0
    )
    angry = advance_bond(
        _bond(trust=0.8, negative_ratio=0.35), BondEvent(acts.RUDE, "medium", 0.5), 0
    )
    assert 0.8 - angry.trust == pytest.approx(2 * (0.8 - calm.trust))


def test_boundary_push_costs_trust_only() -> None:
    after = advance_bond(
        _bond(trust=0.8, attachment=0.5, negative_ratio=0.35),
        BondEvent(acts.BOUNDARY_PUSH, "medium"),
        0,
    )
    assert after.trust < 0.8
    assert after.attachment == pytest.approx(0.5)


def test_the_negative_ratio_tracks_negative_turns_only() -> None:
    rude = advance_bond(_bond(), BondEvent(acts.RUDE, "medium"), 0)
    friendly = advance_bond(rude, BondEvent(acts.AFFECTION, "medium"), 0)
    assert rude.negative_ratio == pytest.approx(0.15)
    assert friendly.negative_ratio == pytest.approx(0.15 * 0.85)


def test_an_apology_after_irritation_repairs_trust() -> None:
    start = _bond(trust=0.5, attachment=0.3)
    calm = advance_bond(start, BondEvent(acts.APOLOGY, "medium", 0.0), 0)
    sorry = advance_bond(start, BondEvent(acts.APOLOGY, "medium", 0.5), 0)
    assert sorry.trust - calm.trust == pytest.approx(0.04)


def test_unknown_act_changes_nothing_but_the_ratio() -> None:
    after = advance_bond(_bond(trust=0.6, attachment=0.4), BondEvent("shrug", "medium"), 0)
    assert (after.trust, after.attachment) == (0.6, 0.4)


# ── Absence ──────────────────────────────────────────────────────────────────


def test_nothing_drifts_inside_the_grace_period() -> None:
    peak = _bond(trust=1.0, attachment=1.0, trust_peak=1.0, attachment_peak=1.0)
    after = decay_bond(peak, ABSENCE_GRACE_SEC)
    assert (after.trust, after.attachment) == (1.0, 1.0)


def test_floors_follow_the_peak() -> None:
    assert attachment_floor(1.0) == pytest.approx(0.6)
    assert trust_floor(1.0) == pytest.approx(0.85)
    assert trust_floor(0.4) == pytest.approx(0.5)


def test_a_long_absence_converges_on_the_floors() -> None:
    peak = _bond(trust=1.0, attachment=1.0, trust_peak=1.0, attachment_peak=1.0)
    after = decay_bond(peak, 3000 * SECONDS_PER_DAY)
    assert after.trust == pytest.approx(0.85, abs=1e-3)
    assert after.attachment == pytest.approx(0.6, abs=1e-3)


def test_lost_trust_heals_toward_neutral_with_a_three_day_half_life() -> None:
    after = decay_bond(_bond(trust=0.1, trust_peak=0.5), 3 * SECONDS_PER_DAY)
    assert after.trust == pytest.approx(0.5 - 0.4 / 2)


def test_a_value_already_under_its_floor_is_left_alone() -> None:
    after = decay_bond(
        _bond(trust=0.6, trust_peak=1.0, attachment=0.2, attachment_peak=0.9), 90 * SECONDS_PER_DAY
    )
    assert (after.trust, after.attachment) == (0.6, 0.2)


def test_elapsed_seconds_ignores_a_missing_or_future_timestamp() -> None:
    assert elapsed_seconds(0, 5_000) == 0.0
    assert elapsed_seconds(10_000, 5_000) == 0.0
    assert elapsed_seconds(1_000, 4_000) == 3.0


# ── Properties ───────────────────────────────────────────────────────────────


@settings(max_examples=200, deadline=None)
@given(bonds, events, elapsed)
def test_every_value_stays_in_range_and_peaks_never_fall(bond, event, gap) -> None:
    after = advance_bond(bond, event, gap)
    for value in (after.trust, after.attachment, after.trust_peak, after.attachment_peak):
        assert 0.0 <= value <= 1.0
    assert after.bucket_trust >= 0.0 and after.bucket_attachment >= 0.0
    assert 0.0 <= after.negative_ratio <= 1.0
    assert after.trust_peak >= bond.trust_peak
    assert after.attachment_peak >= bond.attachment_peak
    assert after.trust_peak >= after.trust
    assert after.attachment_peak >= after.attachment


@settings(max_examples=200, deadline=None)
@given(bonds, events)
def test_a_single_turn_never_moves_a_dimension_past_its_cap(bond, event) -> None:
    after = advance_bond(bond, event, 0.0)
    assert abs(after.trust - bond.trust) <= TURN_CAP_TRUST + 1e-9
    assert abs(after.attachment - bond.attachment) <= TURN_CAP_ATTACHMENT + 1e-9


@settings(max_examples=200, deadline=None)
@given(
    bonds,
    st.sampled_from([acts.RUDE, acts.BOUNDARY_PUSH]),
    st.sampled_from(["low", "medium", "high"]),
    unit,
)
def test_hostile_acts_never_raise_trust_or_attachment(bond, act, strength, irritation) -> None:
    after = advance_bond(bond, BondEvent(act, strength, irritation), 0.0)
    assert after.trust <= bond.trust + 1e-12
    assert after.attachment <= bond.attachment + 1e-12


@settings(max_examples=200, deadline=None)
@given(bonds, elapsed)
def test_absence_never_raises_a_bond_above_its_value_or_neutral_trust(bond, gap) -> None:
    after = decay_bond(bond, gap)
    assert after.attachment <= bond.attachment + 1e-12
    assert after.trust <= max(bond.trust, 0.5) + 1e-12
    assert after.trust >= min(bond.trust, 0.5) - 1e-12


@settings(max_examples=100, deadline=None)
@given(bonds, events, elapsed)
def test_the_same_input_gives_the_same_output(bond, event, gap) -> None:
    assert advance_bond(bond, event, gap) == advance_bond(bond, event, gap)
