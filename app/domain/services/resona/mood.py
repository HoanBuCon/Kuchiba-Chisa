"""RESONA v2 mood: one valence axis computed in code, plus directive hysteresis (EMO-001).

Mood is a slow low-pass filter over what the user did, so one noisy label cannot swing Chisa's
tone. Hysteresis keeps the last behavioural directive until a state moves clearly past its edge.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import replace

from app.domain.entities.emotion import EmotionState
from app.domain.services.resona import acts

SECONDS_PER_HOUR = 3600.0

MOOD_BASELINE = 0.1
MOOD_SMOOTHING = 0.25
MOOD_HALF_LIFE_SEC = 6 * SECONDS_PER_HOUR
MOOD_MIN = -1.0
MOOD_MAX = 1.0

VALENCE_BY_ACT: dict[str, float] = {
    acts.AFFECTION: 0.8,
    acts.GOOD_NEWS: 0.7,
    acts.TEASE: 0.4,
    acts.CHITCHAT: 0.2,
    acts.LORE_QUESTION: 0.1,
    acts.APOLOGY: 0.3,
    # Sharing a hard time is trust, not displeasure with Senpai: mood below zero means the latter.
    acts.CONFIDE_SAD: 0.1,
    acts.VENT_OTHER: 0.0,
    acts.BOUNDARY_PUSH: -0.5,
    acts.RUDE: -0.9,
}

DIRECTIVE_KEY_MAX_LENGTH = 32
# Channels whose thresholds select a directive; a probe nudges each by the margin.
HYSTERESIS_CHANNELS = (
    "irritation",
    "sadness",
    "trust",
    "attachment",
    "joy",
    "shyness",
    "curiosity",
    "comfort",
)
HYSTERESIS_MARGIN = 0.05
# Slow state the v3 posture gate reads: (margin, low, high). The ratio margin stays under the
# 0.0275 a second insult adds, so the gate still opens on that line.
SLOW_PROBES: dict[str, tuple[float, float, float]] = {
    "mood_valence": (0.05, MOOD_MIN, MOOD_MAX),
    "negative_ratio": (0.02, 0.0, 1.0),
}

_DIRECTIVE_HEADER = re.compile(
    r"\[(DYAD EMOTION|RELATIONSHIP PEAK|DEFENSE DIRECTIVE|EMOTIONAL DIRECTIVE|BEHAVIORAL BASELINE)"
    r"[:\s]*([^\]]*)\]"
)
_KIND_PREFIX = {
    "DYAD EMOTION": "dyad",
    "RELATIONSHIP PEAK": "peak",
    "DEFENSE DIRECTIVE": "def",
    "EMOTIONAL DIRECTIVE": "emo",
    "BEHAVIORAL BASELINE": "base",
}
_NON_WORD = re.compile(r"[^a-z0-9]+")


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def decayed_mood(mood: float, elapsed_sec: float) -> float:
    """Mood relaxed toward the personality baseline after elapsed_sec."""
    keep = 0.5 ** (max(0.0, elapsed_sec) / MOOD_HALF_LIFE_SEC)
    return MOOD_BASELINE + (mood - MOOD_BASELINE) * keep


def advance_mood(mood: float, act: str | None, strength: str, elapsed_sec: float) -> float:
    """Mood after one turn: decay, then a pull toward the act's valence scaled by strength."""
    relaxed = decayed_mood(mood, elapsed_sec)
    valence = VALENCE_BY_ACT.get(act or "")
    if valence is None:
        return _clamp(relaxed, MOOD_MIN, MOOD_MAX)
    target = valence * acts.strength_factor(strength)
    return _clamp(relaxed + MOOD_SMOOTHING * (target - relaxed), MOOD_MIN, MOOD_MAX)


def directive_key(directive: str) -> str:
    """A short stable id for a directive block, read from its header so wording may change."""
    match = _DIRECTIVE_HEADER.search(directive)
    if match is None:
        return "base:unknown"
    kind, title = match.groups()
    slug = _NON_WORD.sub("_", title.lower()).strip("_")
    return f"{_KIND_PREFIX[kind]}:{slug}"[:DIRECTIVE_KEY_MAX_LENGTH]


def _probes(emotion: EmotionState) -> list[EmotionState]:
    probes = []
    for channel in HYSTERESIS_CHANNELS:
        for sign in (-1.0, 1.0):
            moved = _clamp(getattr(emotion, channel) + sign * HYSTERESIS_MARGIN, 0.0, 1.0)
            probe = replace(emotion)
            setattr(probe, channel, moved)
            probes.append(probe)
    for channel, (margin, low, high) in SLOW_PROBES.items():
        for sign in (-1.0, 1.0):
            probe = replace(emotion)
            setattr(probe, channel, _clamp(getattr(emotion, channel) + sign * margin, low, high))
            probes.append(probe)
    return probes


def hold_directive(
    emotion: EmotionState,
    last_directive: str | None,
    pick: Callable[[EmotionState], str],
) -> EmotionState:
    """The state to render: nudged within the margin when that keeps the last directive."""
    if last_directive is None or directive_key(pick(emotion)) == last_directive:
        return emotion
    for probe in _probes(emotion):
        if directive_key(pick(probe)) == last_directive:
            return probe
    return emotion
