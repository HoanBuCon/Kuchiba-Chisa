"""EMO-001: regression of the current engine's trajectories (design tables 3.1 and 3.2).

The ranges pin today's behaviour so the RESONA v2 rewrite changes it on purpose, not by accident.
"""

from __future__ import annotations

import random
import re
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.domain.services.emotion_engine import VALID_ARCHETYPES, VALID_STANCES, EmotionEngine
from app.domain.services.state_manager import StateManager
from tests.sim.resona_sim import (
    ALL_DAYS,
    DAY_MS,
    NEVER,
    START_MS,
    TURN_GAP_MS,
    fresh_state,
    median_first_days,
)


def _within(measured: dict[str, int], expected: dict[str, tuple[int, int]]) -> None:
    for name, (low, high) in expected.items():
        assert low <= measured[name] <= high, f"{name}={measured[name]} outside [{low}, {high}]"


# ── Table 3.1: relationship pace ─────────────────────────────────────────────


@pytest.mark.parametrize(
    ("mix", "turns_per_day", "active_days", "expected"),
    [
        pytest.param(
            "average_0hostile",
            30,
            ALL_DAYS,
            {"T4": (1, 3), "T5": (7, 11), "A3": (1, 3), "A4": (2, 4), "A5": (5, 7)},
            id="average-0pct-hostile",
        ),
        pytest.param(
            "average_2hostile",
            30,
            ALL_DAYS,
            {"T4": (3, 5), "T5": (20, 32), "A3": (1, 2), "A4": (3, 5), "A5": (7, 10)},
            id="average-2pct-hostile",
        ),
        pytest.param(
            "average_5hostile",
            30,
            ALL_DAYS,
            {"T4": (4, 6), "T5": (NEVER, NEVER), "A3": (1, 2), "A4": (4, 6), "A5": (24, 34)},
            id="average-5pct-hostile-never-reaches-T5",
        ),
        pytest.param(
            "average_5hostile",
            8,
            frozenset({0, 2, 4}),
            {
                "T4": (NEVER, NEVER),
                "T5": (NEVER, NEVER),
                "A3": (8, 12),
                "A4": (27, 36),
                "A5": (NEVER, NEVER),
            },
            id="light-8-per-day-3-days-a-week",
        ),
        pytest.param(
            "average_5hostile",
            150,
            ALL_DAYS,
            {"T4": (1, 1), "T5": (32, 44), "A3": (1, 1), "A4": (1, 3), "A5": (NEVER, NEVER)},
            id="heavy-150-per-day-hits-T4-on-day-one",
        ),
        pytest.param(
            "lore_only",
            30,
            ALL_DAYS,
            {
                "T4": (NEVER, NEVER),
                "T5": (NEVER, NEVER),
                "A3": (1, 3),
                "A4": (5, 7),
                "A5": (11, 15),
            },
            id="lore-only-reaches-A5-before-friendly-users",
        ),
        pytest.param(
            "hostile",
            30,
            ALL_DAYS,
            {name: (NEVER, NEVER) for name in ("T4", "T5", "A3", "A4", "A5")},
            id="hostile-never-bonds",
        ),
    ],
)
def test_relationship_pace_matches_design_table(mix, turns_per_day, active_days, expected) -> None:
    _within(median_first_days(mix, turns_per_day, active_days), expected)


# ── Table 3.2: absence, insult, label noise ──────────────────────────────────

NEUTRAL = {"reaction": "neutral", "user_stance": "neutral", "intensity": 0.3, "variance": 0.0}
LOVING = {"reaction": "calm_warmth", "user_stance": "loving", "intensity": 0.5, "variance": 0.2}
HOSTILE = {"reaction": "guarded_cold", "user_stance": "hostile", "intensity": 0.7, "variance": -0.5}


@pytest.mark.parametrize(
    ("days_away", "trust", "attachment"),
    [(1, 0.91, 0.95), (3, 0.83, 0.95), (7, 0.73, 0.95), (30, 0.52, 0.95), (90, 0.50, 0.95)],
)
def test_absence_erodes_trust_but_never_attachment(days_away, trust, attachment) -> None:
    state = fresh_state(trust=0.95, attachment=0.95)
    EmotionEngine().update(state, sentiment_analysis=NEUTRAL, now_ms=START_MS + days_away * DAY_MS)
    assert state.trust == pytest.approx(trust, abs=0.02)
    assert state.attachment == pytest.approx(attachment, abs=0.02)


def test_one_hostile_turn_at_the_peak_costs_about_25_loving_turns() -> None:
    engine, state = EmotionEngine(), fresh_state(trust=0.95, attachment=0.95)
    now_ms = START_MS + 60_000
    engine.update(state, sentiment_analysis=HOSTILE, now_ms=now_ms)
    assert state.trust == pytest.approx(0.82, abs=0.02)
    assert state.attachment == pytest.approx(0.91, abs=0.02)

    turns = 0
    while state.trust < 0.90 and turns < 500:
        now_ms += TURN_GAP_MS
        turns += 1
        engine.update(state, sentiment_analysis=LOVING, now_ms=now_ms)
    assert 20 <= turns <= 30


def _directive_label(state, now) -> str:
    text = StateManager.get_unified_directive(state, state.attachment, 0.0, now=now)
    tags = re.findall(
        r"\[(?:DYAD EMOTION|RELATIONSHIP PEAK|DEFENSE DIRECTIVE|EMOTIONAL DIRECTIVE"
        r"|BEHAVIORAL BASELINE): ([^\]]+)\]",
        text,
    )
    return tags[-1] if tags else "?"


def _noisy_run(noise: float):
    now = datetime(2026, 12, 9, 14, 0, tzinfo=ZoneInfo("Asia/Ho_Chi_Minh"))
    rng, engine = random.Random(7), EmotionEngine()
    state = fresh_state(trust=0.7, attachment=0.5)
    previous, flips, now_ms = _directive_label(state, now), 0, START_MS
    for _ in range(60):
        now_ms += TURN_GAP_MS
        sentiment = NEUTRAL | {"reaction": "calm_warmth", "intensity": 0.4}
        if rng.random() < noise:
            sentiment = {
                "reaction": rng.choice(sorted(VALID_ARCHETYPES)),
                "user_stance": rng.choice(sorted(VALID_STANCES)),
                "intensity": round(rng.uniform(0.1, 0.9), 2),
                "variance": 0.0,
            }
        engine.update(state, sentiment_analysis=sentiment, now_ms=now_ms)
        label = _directive_label(state, now)
        flips += label != previous
        previous = label
    return state, flips / 6


@pytest.mark.parametrize(
    ("noise", "flips_per_10_turns", "trust", "attachment"),
    [(0.0, (0.3, 1.0), (0.60, 0.80), (0.60, 0.80)), (0.4, (1.8, 3.2), (0.40, 0.65), (0.25, 0.50))],
)
def test_label_noise_destabilises_the_current_engine(
    noise, flips_per_10_turns, trust, attachment
) -> None:
    state, flips = _noisy_run(noise)
    assert flips_per_10_turns[0] <= flips <= flips_per_10_turns[1]
    assert trust[0] <= state.trust <= trust[1]
    assert attachment[0] <= state.attachment <= attachment[1]
