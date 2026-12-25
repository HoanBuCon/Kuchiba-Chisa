"""STD-TEST-006: `EmotionEngine.update` outputs recorded from a fixed seeded input sequence."""

from __future__ import annotations

import hashlib
import math
import random
from dataclasses import asdict
from typing import Any
from uuid import UUID

from app.domain.entities.emotion import EMOTION_DIMENSIONS, EmotionState
from app.domain.services.emotion_engine import VALID_ARCHETYPES, VALID_STANCES, EmotionEngine

NOW_MS = 1_800_000_000_000
TURNS_PER_BLOCK = 250
# Coarse enough to absorb a last-bit libm difference between platforms.
DECIMALS = 10

_FLAGS = (
    "is_positive",
    "is_negative",
    "is_rude",
    "is_neutral",
    "chisa_sad",
    "chisa_happy",
    "chisa_annoyed",
    "chisa_flustered",
)
_REACTIONS = (*sorted(VALID_ARCHETYPES), "  Playful_Pout ", "unknown", "", None)
_STANCES = (*sorted(VALID_STANCES), " HOSTILE ", "unknown", "", None)
_NUMBERS = (None, "0.7", "junk", math.nan, math.inf, -5.0, 0.0, 5.0)


def _number(rng: random.Random, low: float, high: float) -> Any:
    return rng.choice(_NUMBERS) if rng.random() < 0.2 else rng.uniform(low, high)


def _structured(rng: random.Random) -> dict[str, Any]:
    reaction_key, variance_key = rng.choice(
        (("reaction", "variance"), ("primary_emotion", "valence"))
    )
    full = {
        reaction_key: rng.choice(_REACTIONS),
        "user_stance": rng.choice(_STANCES),
        "intensity": _number(rng, 0.0, 1.0),
        variance_key: _number(rng, -1.0, 1.0),
    }
    return {name: value for name, value in full.items() if rng.random() < 0.85}


def _flags(rng: random.Random, chance: float) -> dict[str, Any]:
    return {name: True for name in _FLAGS if rng.random() < chance}


def _keywords(rng: random.Random) -> dict[str, Any]:
    optional = {
        "intensity": lambda: _number(rng, 0.0, 1.0),
        "valence": lambda: _number(rng, -1.0, 1.0),
        "variance": lambda: _number(rng, -1.0, 1.0),
        "primary_emotion": lambda: rng.choice(_REACTIONS),
        "reaction": lambda: rng.choice(_REACTIONS),
        "user_stance": lambda: rng.choice(_STANCES),
    }
    chosen = {name: draw() for name, draw in optional.items() if rng.random() < 0.15}
    return chosen | _flags(rng, 0.2)


def _state(rng: random.Random) -> EmotionState:
    values = {
        name: rng.choice((0.0, 1.0, rng.random(), rng.random())) for name in EMOTION_DIMENSIONS
    }
    state = EmotionState(user_id=UUID(int=0), updated_at=rng.choice((0, NOW_MS)), **values)
    if rng.random() < 0.05:
        setattr(state, rng.choice(EMOTION_DIMENSIONS), None)
    return state


def _rounded(value: Any) -> Any:
    return format(value, f".{DECIMALS}f") if isinstance(value, float) else value


def _block_digest(seed: int) -> str:
    """Chain turns on a state that is now and then redrawn, so extremes are reached too."""
    rng = random.Random(seed)
    engine = EmotionEngine()
    digest = hashlib.sha256()
    state, now_ms = _state(rng), NOW_MS
    for _ in range(TURNS_PER_BLOCK):
        if rng.random() < 0.3:
            state = _state(rng)
        now_ms += rng.choice((0, 1_000, 600_000, 86_400_000))
        # Structured labels, loose keywords, or only the legacy boolean flags.
        shape = rng.choice(("structured", "keywords", "flags"))
        arguments = _flags(rng, 0.15) if shape == "flags" else _keywords(rng)
        if shape == "structured":
            arguments["sentiment_analysis"] = _structured(rng)
        delta = engine.update(state, now_ms=now_ms, **arguments)
        outputs = [*asdict(delta).values(), *state.values().values(), state.updated_at]
        digest.update(repr([_rounded(value) for value in outputs]).encode())
    return digest.hexdigest()[:16]


def test_update_reproduces_the_recorded_outputs() -> None:
    assert {seed: _block_digest(seed) for seed in _RECORDED} == _RECORDED


_RECORDED: dict[int, str] = {
    0: "58e53a495fcf91a5",
    1: "6c7e92649d829100",
    2: "ffa0d9156c0f3b87",
    3: "08290e3eb4e09f91",
    4: "67238352c3c54c30",
    5: "f24a3852707c5065",
    6: "9f5dc4e26bfba979",
    7: "eb560cdc804835bf",
    8: "05193df67d2bb765",
    9: "3933dd23d16e0969",
    10: "eb460572371ff5b4",
    11: "9d2323a22001f152",
}
