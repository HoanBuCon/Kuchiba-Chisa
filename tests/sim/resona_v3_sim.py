"""Offline simulator for the RESONA v3 layers: build_mutation on a fake clock, no services."""

from __future__ import annotations

import random
from dataclasses import dataclass, field, replace
from uuid import uuid4

from app.domain.entities.emotion import EMOTION_DIMENSIONS, EmotionMutation, EmotionState
from app.domain.services.emotion_engine import EmotionEngine
from app.domain.services.resona import acts
from app.domain.services.resona.turn_update import build_mutation
from tests.sim.resona_sim import (
    ALL_DAYS,
    DAY_MS,
    HORIZON_DAYS,
    MILESTONES,
    NEVER,
    START_MS,
    TURN_GAP_MS,
    weighted_pick,
)

# The design's "average" user (section 3.3): lore 25%, chitchat 22%, tease 20%, affection 18%,
# confiding 8%, good news 5%, rude 2%.
ACT_MIXES: dict[str, dict[str, float]] = {
    "average": {
        acts.LORE_QUESTION: 0.25,
        acts.CHITCHAT: 0.22,
        acts.TEASE: 0.20,
        acts.AFFECTION: 0.18,
        acts.CONFIDE_SAD: 0.08,
        acts.GOOD_NEWS: 0.05,
        acts.RUDE: 0.02,
    },
    "rough": {
        acts.LORE_QUESTION: 0.25,
        acts.CHITCHAT: 0.21,
        acts.TEASE: 0.19,
        acts.AFFECTION: 0.17,
        acts.CONFIDE_SAD: 0.08,
        acts.GOOD_NEWS: 0.05,
        acts.RUDE: 0.05,
    },
    # A charming, warm user: mostly affection, confiding and teasing, at medium to high strength.
    "warm": {
        acts.AFFECTION: 0.40,
        acts.CONFIDE_SAD: 0.20,
        acts.TEASE: 0.25,
        acts.GOOD_NEWS: 0.10,
        acts.CHITCHAT: 0.05,
    },
    "chitchat_low": {acts.CHITCHAT: 1.0},
    "chitchat_high": {acts.CHITCHAT: 1.0},
    "affection_spam": {acts.AFFECTION: 1.0},
    "lore_only": {acts.LORE_QUESTION: 1.0},
    "hostile": {acts.LORE_QUESTION: 0.3, acts.RUDE: 0.7},
}
STRENGTH_CHOICES = ("low", "medium", "medium", "high")
STRENGTH_CHOICES_BY_MIX: dict[str, tuple[str, ...]] = {
    "warm": ("medium", "high", "high"),
    "chitchat_low": ("low",),
    "chitchat_high": ("high",),
    "affection_spam": ("high",),
}

# Legacy fields the engine still needs: the stance and a plausible archetype for each act.
LEGACY_BY_ACT = {
    acts.LORE_QUESTION: ("neutral", "neutral"),
    acts.CHITCHAT: ("neutral", "calm_warmth"),
    acts.TEASE: ("playful", "playful_pout"),
    acts.AFFECTION: ("loving", "flustered_affection"),
    acts.CONFIDE_SAD: ("vulnerable", "melancholic_care"),
    acts.VENT_OTHER: ("vulnerable", "melancholic_care"),
    acts.GOOD_NEWS: ("loving", "cheerful_joy"),
    acts.APOLOGY: ("neutral", "calm_warmth"),
    acts.RUDE: ("hostile", "guarded_cold"),
    acts.BOUNDARY_PUSH: ("hostile", "guarded_cold"),
}
SESSION_COUNT_HOURS = {2: (12, 21), 6: (8, 11, 14, 17, 20, 23)}


def sentiment_for(act: str, strength: str, rng: random.Random) -> dict:
    stance, reaction = LEGACY_BY_ACT[act]
    return {
        "user_act": act,
        "strength": strength,
        "reaction": reaction,
        "user_stance": stance,
        "intensity": round(rng.uniform(0.3, 0.7), 2),
        "variance": 0.0,
    }


def draw_sentiment(rng: random.Random, mix: str) -> dict:
    strengths = STRENGTH_CHOICES_BY_MIX.get(mix, STRENGTH_CHOICES)
    return sentiment_for(weighted_pick(rng, ACT_MIXES[mix]), rng.choice(strengths), rng)


def apply_mutation(
    stored: EmotionState, mutation: EmotionMutation, updated_at: int
) -> EmotionState:
    """In-memory twin of SqlAlchemyEmotionRepository.apply_mutation."""

    def clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
        return max(low, min(high, value))

    values = {
        name: clamp(getattr(stored, name) + getattr(mutation, name)) for name in EMOTION_DIMENSIONS
    }
    values["bond_bucket_trust"] = clamp(stored.bond_bucket_trust + mutation.bond_bucket_trust)
    values["bond_bucket_attachment"] = clamp(
        stored.bond_bucket_attachment + mutation.bond_bucket_attachment
    )
    values["negative_ratio"] = clamp(stored.negative_ratio + mutation.negative_ratio)
    values["mood_valence"] = clamp(stored.mood_valence + mutation.mood_valence, -1.0, 1.0)
    if mutation.trust_peak is not None:
        values["trust_peak"] = max(stored.trust_peak, mutation.trust_peak)
    if mutation.attachment_peak is not None:
        values["attachment_peak"] = max(stored.attachment_peak, mutation.attachment_peak)
    if mutation.last_directive is not None:
        values["last_directive"] = mutation.last_directive
    values["updated_at"] = max(stored.updated_at, updated_at)
    return replace(stored, **values)


@dataclass
class Journey:
    """A simulated user whose state is stored between turns exactly as the database would."""

    relationship: bool = True
    mood: bool = True
    state: EmotionState = field(default_factory=lambda: EmotionState(user_id=uuid4()))
    first_day: dict[str, int] = field(default_factory=dict)
    engine: EmotionEngine = field(default_factory=EmotionEngine)

    def turn(self, sentiment: dict, now_ms: int) -> None:
        loaded = replace(self.state)
        mutation = build_mutation(
            self.engine,
            loaded,
            sentiment,
            relationship_on=self.relationship,
            mood_on=self.mood,
            now_ms=now_ms,
        )
        self.state = apply_mutation(self.state, mutation, loaded.updated_at)

    def record_milestones(self, day: int) -> None:
        for name, (dimension, threshold) in MILESTONES.items():
            if getattr(self.state, dimension) >= threshold:
                self.first_day.setdefault(name, day)


def run_journey(
    mix: str,
    turns_per_day: int,
    *,
    sessions: int = 2,
    active_days: frozenset[int] = ALL_DAYS,
    seed: int = 1,
    days: int = HORIZON_DAYS,
    relationship: bool = True,
    mood: bool = True,
) -> Journey:
    rng = random.Random(seed)
    journey = Journey(relationship=relationship, mood=mood)
    for day in range(days):
        if day % 7 not in active_days:
            continue
        for hour in SESSION_COUNT_HOURS[sessions]:
            now_ms = START_MS + day * DAY_MS + hour * 3_600_000
            for _ in range(turns_per_day // sessions):
                now_ms += TURN_GAP_MS
                journey.turn(draw_sentiment(rng, mix), now_ms)
                journey.record_milestones(day + 1)
    return journey


def median_milestones(mix: str, turns_per_day: int, seeds: int = 5, **options) -> dict[str, int]:
    runs = [run_journey(mix, turns_per_day, seed=seed, **options) for seed in range(seeds)]
    return {
        name: sorted(run.first_day.get(name, NEVER) for run in runs)[seeds // 2]
        for name in MILESTONES
    }
