"""EMO-008: design targets of the RESONA v2 relationship and mood layers, flags on.

Numbers are medians over seeds of the offline simulator (design sections 3.3 and 4.4).
"""

from __future__ import annotations

import random
from dataclasses import replace
from uuid import uuid4

import pytest

from app.domain.entities.emotion import EmotionState
from app.domain.services.emotion_engine import EmotionEngine
from app.domain.services.resona import acts, mood, relationship
from app.domain.services.resona.turn_update import build_mutation, hold_for_read, pick_directive
from tests.sim.resona_sim import DAY_MS, NEVER, START_MS, TURN_GAP_MS
from tests.sim.resona_v3_sim import (
    LEGACY_BY_ACT,
    SESSION_COUNT_HOURS,
    Journey,
    apply_mutation,
    draw_sentiment,
    median_milestones,
    run_journey,
    sentiment_for,
)

T4_MIN_TRUST = 0.75
PEAK_TRUST_RECOVERED = 0.95
PEAK_ATTACHMENT_RECOVERED = 0.9
RETURN_HORIZON_DAYS = 20
RETURN_TURNS_PER_SESSION = 15
A4_MIN_ATTACHMENT = 0.70
LIGHT_DAYS = frozenset({0, 2, 4})
WARM_TURNS_PER_DAY = (40, 50, 60)
SPAM_TURNS_PER_DAY = 60
UNLIMITED_BUCKET = 1e9


def _within(measured: dict[str, int], expected: dict[str, tuple[int, int]]) -> None:
    for name, (low, high) in expected.items():
        assert low <= measured[name] <= high, f"{name}={measured[name]} outside [{low}, {high}]"


# ── Pace: average, rough, light and heavy users ──────────────────────────────


def test_average_user_reaches_t5_and_a5_in_six_to_eight_days() -> None:
    measured = median_milestones("average", 30)
    _within(measured, {"T5": (6, 8), "A5": (6, 8), "T4": (3, 5), "A3": (3, 5), "A4": (5, 7)})


def test_rough_talker_gets_there_a_little_later() -> None:
    average, rough = median_milestones("average", 30), median_milestones("rough", 30)
    assert rough["T5"] >= average["T5"]
    _within(rough, {"T5": (7, 10), "A5": (7, 10)})


def test_a_warm_user_bonds_much_faster_than_an_average_one() -> None:
    average = median_milestones("average", 30)
    for turns_per_day in WARM_TURNS_PER_DAY:
        warm = median_milestones("warm", turns_per_day)
        _within(warm, {"T5": (2, 3), "A5": (2, 3)})
        assert warm["A5"] * 2 <= average["A5"]


def test_quality_beats_volume() -> None:
    faint = median_milestones("chitchat_low", 50)
    heartfelt = median_milestones("chitchat_high", 50)
    assert faint["A5"] >= 2 * heartfelt["A5"]
    assert faint["A5"] > median_milestones("average", 30)["A5"]


def test_a_day_of_one_act_spam_is_damped(monkeypatch) -> None:
    damped = run_journey("affection_spam", SPAM_TURNS_PER_DAY, days=1)
    monkeypatch.setattr(relationship, "BUCKET_CAPACITY_TRUST", UNLIMITED_BUCKET)
    monkeypatch.setattr(relationship, "BUCKET_CAPACITY_ATTACHMENT", UNLIMITED_BUCKET)
    free = run_journey("affection_spam", SPAM_TURNS_PER_DAY, days=1)
    assert damped.state.attachment < 0.6 * free.state.attachment


def test_heavy_volume_is_not_capped_but_the_bond_is_not_instant() -> None:
    measured = median_milestones("average", 150, sessions=6)
    _within(measured, {"T5": (2, 3), "A5": (2, 3)})


def test_light_user_takes_over_a_month() -> None:
    measured = median_milestones("average", 8, active_days=LIGHT_DAYS)
    _within(measured, {"T5": (35, 55), "A5": (40, 60)})


def test_lore_only_user_stops_at_t3_and_a3() -> None:
    journey = run_journey("lore_only", 30)
    assert journey.state.trust < T4_MIN_TRUST
    assert journey.state.attachment < A4_MIN_ATTACHMENT
    assert journey.first_day.get("A3", NEVER) <= 12
    assert "T4" not in journey.first_day and "A4" not in journey.first_day


def test_hostile_user_never_earns_the_bond() -> None:
    journey = run_journey("hostile", 30, days=30)
    assert journey.state.trust < 0.5
    assert not journey.first_day


# ── Absence table (design 3.3) ───────────────────────────────────────────────

ABSENCE_ROWS = [
    (7, 0.99, 0.96),
    (14, 0.98, 0.91),
    (30, 0.96, 0.81),
    (90, 0.90, 0.65),
    (180, 0.87, 0.61),
]


def _peak_state() -> EmotionState:
    return EmotionState(
        user_id=uuid4(),
        trust=1.0,
        attachment=1.0,
        trust_peak=1.0,
        attachment_peak=1.0,
        updated_at=START_MS,
    )


@pytest.mark.parametrize(("days_away", "trust", "attachment"), ABSENCE_ROWS)
def test_absence_drifts_toward_peak_floors(days_away, trust, attachment) -> None:
    journey = Journey(state=_peak_state())
    journey.turn(
        sentiment_for(acts.LORE_QUESTION, "low", random.Random(1)), START_MS + days_away * DAY_MS
    )
    assert journey.state.trust == pytest.approx(trust, abs=0.02)
    assert journey.state.attachment == pytest.approx(attachment, abs=0.02)


def test_nothing_is_lost_within_72_hours() -> None:
    journey = Journey(state=_peak_state())
    journey.turn(sentiment_for(acts.LORE_QUESTION, "low", random.Random(1)), START_MS + 3 * DAY_MS)
    assert journey.state.trust >= 0.999
    assert journey.state.attachment >= 0.999


def _turns_to_regain_peak(days_away: int, seed: int) -> int:
    """Turns at the average pace (30 a day) until the bond is back near its old peak."""
    rng = random.Random(seed)
    journey = Journey(state=_peak_state())
    count = 0
    for day in range(days_away, days_away + RETURN_HORIZON_DAYS):
        for hour in SESSION_COUNT_HOURS[2]:
            now_ms = START_MS + day * DAY_MS + hour * 3_600_000
            for _ in range(RETURN_TURNS_PER_SESSION):
                now_ms += TURN_GAP_MS
                count += 1
                journey.turn(draw_sentiment(rng, "average"), now_ms)
                if journey.state.trust >= PEAK_TRUST_RECOVERED and (
                    journey.state.attachment >= PEAK_ATTACHMENT_RECOVERED
                ):
                    return count
    return count


@pytest.mark.parametrize(("days_away", "turns"), [(30, (15, 40)), (90, (45, 90)), (180, (55, 110))])
def test_returning_user_regains_the_peak_in_dozens_of_turns(days_away, turns) -> None:
    count = _turns_to_regain_peak(days_away, seed=3)
    assert turns[0] <= count <= turns[1]


def test_an_insult_heals_toward_neutral_trust_not_beyond() -> None:
    journey = Journey(state=replace(_peak_state(), trust=0.1, trust_peak=0.6, attachment=0.3))
    journey.turn(sentiment_for(acts.CHITCHAT, "low", random.Random(1)), START_MS + 3 * DAY_MS)
    assert 0.25 < journey.state.trust < 0.5


# ── Penalties scale with the ratio of negative turns ─────────────────────────


def _trust_lost_to_rude_turns(count: int) -> float:
    rng = random.Random(5)
    journey = Journey(state=replace(_peak_state(), trust=0.8, attachment=0.8, trust_peak=0.8))
    now_ms = START_MS
    for _ in range(20):
        now_ms += TURN_GAP_MS
        journey.turn(sentiment_for(acts.AFFECTION, "medium", rng), now_ms)
    before = journey.state
    for _ in range(count):
        now_ms += TURN_GAP_MS
        journey.turn(sentiment_for(acts.RUDE, "medium", rng), now_ms)
    return before.trust - journey.state.trust


def test_a_lone_rude_label_costs_little_but_a_streak_costs_a_lot() -> None:
    lone_loss = _trust_lost_to_rude_turns(1)
    streak_loss = _trust_lost_to_rude_turns(5)
    assert lone_loss < 0.02
    assert streak_loss > 0.15
    assert streak_loss > 5 * lone_loss


# ── Mood hysteresis cuts directive flips under noisy labels ──────────────────

NOISE_ACTS = sorted(LEGACY_BY_ACT)


def _flips_per_10_turns(noise: float, seed: int, layers_on: bool) -> float:
    rng = random.Random(seed)
    journey = Journey(relationship=layers_on, mood=layers_on)
    journey.state = EmotionState(
        user_id=uuid4(),
        trust=0.7,
        attachment=0.5,
        trust_peak=0.7,
        attachment_peak=0.5,
        updated_at=START_MS,
    )

    def shown() -> str:
        state = hold_for_read(journey.state) if layers_on else journey.state
        return mood.directive_key(pick_directive(state))

    previous, flips, now_ms = shown(), 0, START_MS
    for _ in range(60):
        now_ms += TURN_GAP_MS
        act = rng.choice(NOISE_ACTS) if rng.random() < noise else acts.CHITCHAT
        journey.turn(sentiment_for(act, rng.choice(("low", "medium", "high")), rng), now_ms)
        current = shown()
        flips += current != previous
        previous = current
    return flips / 6


@pytest.mark.parametrize("noise", [0.2, 0.4])
def test_noisy_labels_flip_the_directive_less_with_the_layers_on(noise) -> None:
    seeds = range(10)
    off = sum(_flips_per_10_turns(noise, seed, False) for seed in seeds) / len(seeds)
    on = sum(_flips_per_10_turns(noise, seed, True) for seed in seeds) / len(seeds)
    assert on <= 0.8 * off, f"flips off={off:.2f} on={on:.2f}"


def test_flags_off_mutation_is_the_legacy_engine_delta() -> None:
    rng = random.Random(2)
    sentiment = sentiment_for(acts.AFFECTION, "high", rng)
    legacy_state = EmotionState(user_id=uuid4(), updated_at=START_MS)
    legacy = EmotionEngine().update(
        legacy_state, sentiment_analysis=sentiment, now_ms=START_MS + 60_000
    )
    state = EmotionState(user_id=uuid4(), updated_at=START_MS)
    mutation = build_mutation(EmotionEngine(), state, sentiment, now_ms=START_MS + 60_000)
    assert mutation.trust == legacy.trust
    assert mutation.attachment == legacy.attachment
    assert mutation.trust_peak is None
    assert mutation.last_directive is None
    stored = apply_mutation(
        EmotionState(user_id=uuid4(), updated_at=START_MS), mutation, state.updated_at
    )
    assert stored.trust == pytest.approx(legacy_state.trust)
