"""Offline RESONA simulator: the real EmotionEngine on a fake clock, no LLM or services."""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from uuid import uuid4

from app.domain.entities.emotion import EmotionState
from app.domain.services.emotion_engine import EmotionEngine

START_MS = 1_700_000_000_000
DAY_MS = 86_400_000
TURN_GAP_MS = 75_000
SESSION_START_HOURS = (12, 21)
ALL_DAYS = frozenset(range(7))
HORIZON_DAYS = 60
NEVER = 999

# Tier thresholds mirror StateManager.get_trust_tier / get_attachment_tier.
MILESTONES = {
    "T4": ("trust", 0.75),
    "T5": ("trust", 0.90),
    "A3": ("attachment", 0.45),
    "A4": ("attachment", 0.70),
    "A5": ("attachment", 0.88),
}

# Each stance is paired with plausible archetypes, as the designer's script did.
REACTIONS_BY_STANCE = {
    "neutral": (("neutral", 0.5), ("calm_warmth", 0.5)),
    "playful": (("playful_pout", 0.6), ("flustered_affection", 0.4)),
    "loving": (("flustered_affection", 0.7), ("calm_warmth", 0.3)),
    "vulnerable": (("melancholic_care", 0.8), ("calm_warmth", 0.2)),
    "hostile": (("guarded_cold", 0.8), ("playful_pout", 0.2)),
}

STANCE_MIXES = {
    "average_0hostile": {"neutral": 0.5, "playful": 0.2, "loving": 0.2, "vulnerable": 0.1},
    "average_2hostile": {
        "neutral": 0.46,
        "playful": 0.2,
        "loving": 0.2,
        "vulnerable": 0.12,
        "hostile": 0.02,
    },
    "average_5hostile": {
        "neutral": 0.45,
        "playful": 0.2,
        "loving": 0.2,
        "vulnerable": 0.1,
        "hostile": 0.05,
    },
    "lore_only": {"neutral": 1.0},
    "hostile": {"neutral": 0.3, "hostile": 0.7},
}


def weighted_pick(rng: random.Random, weights: dict[str, float] | tuple) -> str:
    items = tuple(weights.items()) if isinstance(weights, dict) else weights
    roll, cumulative = rng.random(), 0.0
    for key, weight in items:
        cumulative += weight
        if roll <= cumulative:
            return key
    return items[-1][0]


def sentiment(rng: random.Random, mix: str) -> dict:
    stance = weighted_pick(rng, STANCE_MIXES[mix])
    return {
        "reaction": weighted_pick(rng, REACTIONS_BY_STANCE[stance]),
        "user_stance": stance,
        "intensity": round(rng.uniform(0.3, 0.7), 2),
        "variance": 0.0,
    }


def fresh_state(**values: float) -> EmotionState:
    return EmotionState(user_id=uuid4(), updated_at=START_MS, **values)


@dataclass
class Trajectory:
    state: EmotionState
    first_day: dict[str, int] = field(default_factory=dict)


def run_relationship(
    mix: str,
    turns_per_day: int,
    active_days: frozenset[int] = ALL_DAYS,
    seed: int = 1,
    sessions: int = 2,
) -> Trajectory:
    rng, engine = random.Random(seed), EmotionEngine()
    state = EmotionState(user_id=uuid4())
    trajectory = Trajectory(state)
    for day in range(HORIZON_DAYS):
        if day % 7 not in active_days:
            continue
        for session in range(sessions):
            now_ms = START_MS + day * DAY_MS + SESSION_START_HOURS[session] * 3_600_000
            for _ in range(turns_per_day // sessions):
                now_ms += TURN_GAP_MS
                engine.update(state, sentiment_analysis=sentiment(rng, mix), now_ms=now_ms)
                _record_milestones(trajectory, day + 1)
    return trajectory


def _record_milestones(trajectory: Trajectory, day: int) -> None:
    for name, (dimension, threshold) in MILESTONES.items():
        if getattr(trajectory.state, dimension) >= threshold:
            trajectory.first_day.setdefault(name, day)


def median_first_days(
    mix: str, turns_per_day: int, active_days=ALL_DAYS, seeds=5
) -> dict[str, int]:
    runs = [run_relationship(mix, turns_per_day, active_days, seed) for seed in range(seeds)]
    return {
        name: sorted(run.first_day.get(name, NEVER) for run in runs)[seeds // 2]
        for name in MILESTONES
    }
