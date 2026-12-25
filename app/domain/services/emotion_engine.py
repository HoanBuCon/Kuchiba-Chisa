"""
EmotionEngine — Domain Service (RESONA Engine: Relational & Environmental Synthesis of Organic Neuro-Affect)
Applies non-linear dynamic matrix updates, ambient server resonance, and relational dynamics to EmotionState after each conversation turn.

Design principles:
- Pure domain logic: no HTTP, no DB calls directly.
- Dual-Flag Matrix with Variance Dispersion (reaction + user_stance + intensity + variance).
- Backward-compatible with legacy sentiment_analysis (primary_emotion, valence, intensity) and boolean flags.
- Relational Resonance Matrix (Synergy Modifiers, Pout Shield, Trust Protection).
- Continuous Non-linear Saturation Headroom Law & Homeostasis Exponential Decay.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

from app.domain.entities.emotion import EMOTION_DIMENSIONS
from app.domain.services.resona.bounds import clamp
from app.domain.services.resona.mood import decayed_mood
from app.shared.utils.logger import get_logger

if TYPE_CHECKING:
    from app.domain.entities.emotion import EmotionState

log = get_logger(__name__)


VALID_ARCHETYPES = {
    "calm_warmth",
    "flustered_affection",
    "playful_pout",
    "melancholic_care",
    "cheerful_joy",
    "guarded_cold",
    "neutral"
}

VALID_STANCES = {
    "loving",
    "playful",
    "vulnerable",
    "neutral",
    "hostile"
}


_STANCE_BY_REACTION = {
    "flustered_affection": "loving",
    "playful_pout": "playful",
    "melancholic_care": "vulnerable",
}
# Trust and attachment are relational and follow their own rules.
_STIMULUS_CHANNELS = ("joy", "sadness", "shyness", "curiosity", "comfort", "irritation")


ARCHETYPE_PROFILES: dict[str, dict[str, float]] = {
    "flustered_affection": {"shyness": 0.40, "joy": 0.15, "comfort": 0.20, "sadness": 0.00, "irritation": 0.00, "curiosity": 0.05},
    "playful_pout":        {"shyness": 0.20, "joy": 0.05, "comfort": 0.05, "sadness": 0.00, "irritation": 0.25, "curiosity": 0.10},
    "melancholic_care":    {"shyness": 0.05, "joy": -0.20, "comfort": 0.25, "sadness": 0.35, "irritation": 0.00, "curiosity": 0.10},
    "cheerful_joy":        {"shyness": 0.10, "joy": 0.55, "comfort": 0.20, "sadness": -0.40, "irritation": -0.20, "curiosity": 0.25},
    "guarded_cold":        {"shyness": -0.30, "joy": -0.30, "comfort": -0.40, "sadness": 0.10, "irritation": 0.50, "curiosity": -0.20},
    "calm_warmth":         {"shyness": 0.05, "joy": 0.10, "comfort": 0.30, "sadness": 0.00, "irritation": -0.05, "curiosity": 0.15},
    "neutral":             {"shyness": 0.00, "joy": 0.00, "comfort": 0.05, "sadness": 0.00, "irritation": 0.00, "curiosity": 0.10},
}


STANCE_RELATION_DELTAS: dict[str, dict[str, float]] = {
    "loving":     {"trust_gain": +0.04, "attachment_gain": +0.03},
    "playful":    {"trust_gain": +0.015, "attachment_gain": +0.015},
    # Sharing a confidence builds trust fastest.
    "vulnerable": {"trust_gain": +0.05, "attachment_gain": +0.02},
    "neutral":    {"trust_gain": +0.005, "attachment_gain": +0.005},
    # The only stance that costs trust.
    "hostile":    {"trust_gain": -0.20, "attachment_gain": -0.10},
}


RESONANCE_MATRIX: dict[tuple[str, str], dict[str, Any]] = {
    ("loving", "flustered_affection"): {
        "shyness_mult": 1.5, "attachment_mult": 1.6, "trust_mult": 1.3,
        "comfort_mult": 1.2, "joy_mult": 1.3, "pout_shield": True
    },
    ("loving", "calm_warmth"): {
        "comfort_mult": 1.4, "trust_mult": 1.2, "attachment_mult": 1.3,
        "pout_shield": True
    },
    ("loving", "guarded_cold"): {
        # Unwelcome advances / inappropriate romantic pressure -> Chisa rejects
        "trust_mult": -1.0, "attachment_mult": 0.0, "irritation_gain": 0.10, "comfort_mult": 0.3,
        "pout_shield": False
    },

    ("playful", "playful_pout"): {
        "irritation_gain": 0.08, "attachment_mult": 1.4, "trust_mult": 1.0,
        "pout_shield": True
    },
    ("playful", "flustered_affection"): {
        "shyness_mult": 1.6, "joy_mult": 1.2, "trust_mult": 1.1,
        "pout_shield": True
    },
    ("playful", "guarded_cold"): {
        # Boundary breach / vulgar, offensive, or crude teasing -> Cold withdrawal
        "trust_mult": -1.5, "attachment_mult": 0.0, "attachment_penalty_mult": 1.5, "irritation_gain": 0.15,
        "pout_shield": False
    },

    ("vulnerable", "melancholic_care"): {
        "trust_mult": 1.8, "comfort_mult": 1.5, "sadness_mult": 1.2, "attachment_mult": 1.4,
        "pout_shield": True
    },
    ("vulnerable", "calm_warmth"): {
        "trust_mult": 1.5, "comfort_mult": 1.6, "attachment_mult": 1.2,
        "pout_shield": True
    },
    ("vulnerable", "guarded_cold"): {
        # Deceptive / manipulative vulnerability -> Distrust
        "trust_mult": 0.0, "attachment_mult": 0.0, "curiosity_mult": 0.5,
        "pout_shield": False
    },

    ("hostile", "guarded_cold"): {
        "trust_penalty_mult": 1.8, "attachment_penalty_mult": 1.5, "irritation_mult": 1.8, "shyness_drain": True,
        "pout_shield": False
    },
    ("hostile", "melancholic_care"): {
        "sadness_mult": 2.0, "attachment_penalty_mult": 1.8, "trust_penalty_mult": 1.5,
        "pout_shield": False
    },
    ("hostile", "playful_pout"): {
        "pout_shield": False, "trust_penalty_mult": 1.2, "irritation_mult": 1.5
    },

    ("neutral", "playful_pout"): {
        "irritation_gain": 0.05, "trust_mult": 1.0, "attachment_mult": 1.0,
        "pout_shield": True
    },
    ("neutral", "guarded_cold"): {
        "trust_mult": -0.5, "attachment_mult": 0.0, "pout_shield": False
    },
}


@dataclass(frozen=True)
class _Signals:
    """What a turn says about itself, before validation."""

    reaction: Any = None
    stance: Any = None
    intensity: Any = None
    variance: Any = None


@dataclass(frozen=True)
class _LegacyFlags:
    """The boolean inputs that predate structured sentiment."""

    is_positive: bool
    is_negative: bool
    is_rude: bool
    is_neutral: bool
    chisa_sad: bool
    chisa_happy: bool
    chisa_annoyed: bool
    chisa_flustered: bool


@dataclass(frozen=True)
class _Turn:
    """The validated signals one update applies."""

    reaction: str
    stance: str
    intensity: float
    variance: float


def _with_sentiment(analysis: dict | None, given: _Signals) -> _Signals:
    """Overlay the structured analysis, preferring RESONA 3.0 keys over the 2.0 ones."""
    if not analysis or not isinstance(analysis, dict):
        return given
    intensity, variance = given.intensity, given.variance
    if intensity is None:
        intensity = analysis.get("intensity", 0.5)
    if variance is None:
        variance = analysis.get("variance")
    if variance is None:
        variance = analysis.get("valence", 0.0)
    reaction = analysis.get("reaction") or analysis.get("primary_emotion") or given.reaction
    stance = analysis.get("user_stance") or given.stance
    return _Signals(reaction, stance, intensity, variance)


def _from_user_flags(flags: _LegacyFlags) -> _Signals | None:
    """What the flags about the user's message say; they outrank Chisa's own."""
    if flags.is_rude:
        return _Signals("guarded_cold", "hostile", 0.6 if flags.is_neutral else 0.9, -0.9)
    if flags.is_negative:
        reaction, stance = "calm_warmth", "neutral"
        if flags.chisa_sad:
            reaction, stance = "melancholic_care", "vulnerable"
        elif flags.chisa_annoyed:
            reaction, stance = "playful_pout", "playful"
        return _Signals(reaction, stance, 0.4 if flags.is_neutral else 0.8, -0.7)
    if flags.is_positive:
        reaction = "calm_warmth"
        if flags.chisa_flustered:
            reaction = "flustered_affection"
        elif flags.chisa_happy:
            reaction = "cheerful_joy"
        return _Signals(reaction, "loving", 0.35 if flags.is_neutral else 0.85, 0.8)
    return None


def _from_legacy_flags(flags: _LegacyFlags) -> _Signals:
    """Map the boolean inputs to signals when a turn has no structured sentiment."""
    from_user = _from_user_flags(flags)
    if from_user is not None:
        return from_user
    if flags.chisa_sad:
        return _Signals("melancholic_care", "vulnerable", 0.8, -0.7)
    if flags.chisa_annoyed:
        return _Signals("playful_pout", "playful", 0.8, -0.4)
    if flags.chisa_happy:
        return _Signals("cheerful_joy", "loving", 0.8, 0.8)
    if flags.chisa_flustered:
        return _Signals("flustered_affection", "loving", 0.85, 0.8)
    reaction = "neutral" if flags.is_neutral else "calm_warmth"
    return _Signals(reaction, "neutral", 0.2, 0.0)


def _inferred_stance(reaction: str, variance: float, flags: _LegacyFlags) -> str:
    """The stance implied by the reaction, else by the user flags."""
    if reaction == "guarded_cold" and variance < -0.5:
        return "hostile"
    if reaction in _STANCE_BY_REACTION:
        return _STANCE_BY_REACTION[reaction]
    if flags.is_rude:
        return "hostile"
    return "loving" if flags.is_positive else "neutral"


def _resolve_stance(raw: Any, reaction: str, variance: float, flags: _LegacyFlags) -> str:
    if not raw:
        return _inferred_stance(reaction, variance, flags)
    stance = str(raw).lower().strip()
    return stance if stance in VALID_STANCES else "neutral"


def _validated(signals: _Signals, flags: _LegacyFlags) -> _Turn:
    intensity = clamp(_finite_or(signals.intensity, 0.5), 0.0, 1.0)
    variance = clamp(_finite_or(signals.variance, 0.0), -1.0, 1.0)
    reaction = str(signals.reaction or "calm_warmth").lower().strip()
    if reaction not in VALID_ARCHETYPES:
        reaction = "calm_warmth"
    stance = _resolve_stance(signals.stance, reaction, variance, flags)
    return _Turn(reaction, stance, intensity, variance)


def _pout_shield(state: EmotionState, synergy: dict[str, Any], turn: _Turn) -> bool:
    """Whether irritation is affectionate sulking that must not suppress the warmer channels."""
    if synergy.get("pout_shield", True) is False or turn.stance == "hostile":
        return False
    natural = state.trust >= 0.65 and state.attachment >= 0.25 and turn.reaction == "playful_pout"
    return bool(synergy.get("pout_shield", False) or natural)


def _variance_shift(channel: str, variance: float) -> float:
    if channel == "sadness" and variance < 0:
        return abs(variance) * 0.15
    return variance * 0.15 if channel == "joy" else 0.0


def _channel_scale(channel: str, state: EmotionState, reaction: str) -> float:
    """How much the current bond and mood amplify or damp a stimulus on this channel."""
    negativity = 1.5 - state.trust  # 1.5x to 0.5x
    if channel == "joy":
        return (0.5 + state.trust) * max(0.2, 1.0 - state.sadness)
    if channel == "sadness":
        return negativity * max(0.2, 1.0 - state.joy)
    if channel == "irritation" and reaction == "guarded_cold":
        return negativity
    return 1.0


def _apply_stimulus(
    state: EmotionState, delta: EmotionDelta, synergy: dict[str, Any], turn: _Turn
) -> None:
    profile = ARCHETYPE_PROFILES.get(turn.reaction, ARCHETYPE_PROFILES["calm_warmth"])
    for channel in _STIMULUS_CHANNELS:
        multiplier = synergy.get(f"{channel}_mult", 1.0)
        bonus = synergy.get(f"{channel}_gain", 0.0) or synergy.get(f"{channel}_bonus", 0.0)
        shift = _variance_shift(channel, turn.variance)
        stimulus = (profile.get(channel, 0.0) * turn.intensity * multiplier) + shift + bonus
        stimulus *= _channel_scale(channel, state, turn.reaction)

        # Saturation: a channel near its limit moves less.
        current = getattr(state, channel)
        headroom = 1.0 - current if stimulus >= 0 else current
        setattr(delta, channel, getattr(delta, channel) + stimulus * headroom)


def _trust_change(state: EmotionState, synergy: dict[str, Any], turn: _Turn) -> float:
    base = STANCE_RELATION_DELTAS[turn.stance]["trust_gain"]
    multiplier = synergy.get("trust_mult", 1.0)
    negativity = 1.5 - state.trust
    if turn.stance == "hostile":
        penalty = synergy.get("trust_penalty_mult", 1.0)
        return base * turn.intensity * penalty * negativity * state.trust
    if multiplier < 0 or turn.reaction == "guarded_cold":
        # A negative resonance multiplier, e.g. a playful tease met with cold withdrawal.
        weight = turn.intensity * abs(multiplier if multiplier < 0 else 1.0)
        return -0.035 * weight * negativity * (1.0 + abs(turn.variance)) * state.trust
    return base * turn.intensity * multiplier * (1.0 - state.trust)


def _attachment_withheld(synergy: dict[str, Any], turn: _Turn, pout_shield: bool) -> bool:
    """A guarded or unsafe turn grows no attachment."""
    breach = turn.stance == "hostile" or synergy.get("trust_mult", 1.0) < 0
    return (
        turn.reaction == "guarded_cold"
        or (breach and not pout_shield)
        or synergy.get("attachment_mult", 1.0) <= 0.0
    )


def _attachment_penalty(state: EmotionState, synergy: dict[str, Any], turn: _Turn) -> float:
    multiplier = synergy.get("attachment_penalty_mult", 1.0)
    if not (turn.reaction == "guarded_cold" or turn.stance == "hostile" or multiplier > 1.0):
        return 0.0
    negativity = 1.5 - state.trust
    return -(0.015 * turn.intensity * multiplier * negativity * (1.0 + abs(turn.variance)))


def _attachment_gain(
    state: EmotionState,
    delta: EmotionDelta,
    synergy: dict[str, Any],
    turn: _Turn,
    is_neutral: bool,
) -> float:
    """Warm growth, catalysed by shyness, comfort and joy, only once some trust exists."""
    if state.trust < 0.35:
        return 0.0
    shyness = clamp(state.shyness + delta.shyness)
    comfort = clamp(state.comfort + delta.comfort)
    joy = clamp(state.joy + delta.joy)
    headroom = 1.0 - state.attachment
    catalyst = (0.015 * shyness + 0.010 * comfort + 0.005 * joy) * headroom
    base = STANCE_RELATION_DELTAS[turn.stance]["attachment_gain"]
    multiplier = synergy.get("attachment_mult", 1.0)
    gain = (base * turn.intensity * multiplier + catalyst) * headroom
    if state.trust > 0.60 and is_neutral:
        gain = max(gain, 0.010 * headroom)
    # Single-turn growth rate cap.
    return min(0.03, gain)


def _inhibit_joy_and_sadness(delta: EmotionDelta, joy: float, sadness: float) -> None:
    if joy > 0.15 and sadness > 0.15:
        inhibition = min(joy, sadness) * 0.5
        delta.joy -= inhibition
        delta.sadness -= inhibition


def _scale_channel(state: EmotionState, delta: EmotionDelta, channel: str, factor: float) -> None:
    """Turn the pending delta into one that leaves the channel at `factor` of its new value."""
    current = getattr(state, channel) + getattr(delta, channel)
    setattr(delta, channel, getattr(delta, channel) + (current * factor - current))


def _cross_inhibit(
    state: EmotionState, delta: EmotionDelta, turn: _Turn, pout_shield: bool
) -> None:
    """Antagonistic channels damp each other (Plutchik/Russell coherence)."""
    joy = state.joy + delta.joy
    sadness = state.sadness + delta.sadness
    irritation = state.irritation + delta.irritation
    _inhibit_joy_and_sadness(delta, joy, sadness)

    # Real anger suppresses shyness; a pout keeps it.
    if irritation > 0.35 and not pout_shield:
        _scale_channel(state, delta, "shyness", max(0.0, 1.0 - 2.0 * irritation))

    # Irritation and sadness suppress comfort, except while Chisa is consoling.
    angry = irritation > 0.25 and not pout_shield
    grieving = sadness > 0.35 and turn.reaction != "melancholic_care"
    if angry or grieving:
        factor = max(0.0, 1.0 - (irritation * 1.0 + sadness * 0.8))
        _scale_channel(state, delta, "comfort", factor)

    if sadness > 0.30:
        _scale_channel(state, delta, "curiosity", max(0.2, 1.0 - 0.75 * sadness))


def _withdrawal_penalty(
    state: EmotionState, delta: EmotionDelta, turn: _Turn, pout_shield: bool
) -> float:
    """Attachment lost while Chisa withdraws in anger or hurt."""
    if pout_shield:
        return 0.0
    sadness = state.sadness + delta.sadness
    irritation = state.irritation + delta.irritation
    withdrawing = (
        turn.reaction == "guarded_cold" or turn.stance == "hostile" or irritation >= 0.30
    )
    if not (withdrawing and (sadness > 0.08 or irritation > 0.15)):
        return 0.0
    intensity = sadness * 0.5 + irritation * 1.0
    return min(0.08, intensity * 0.04 * (1.0 + abs(turn.variance)))


@dataclass
class EmotionDelta:
    """Records the changes applied this turn for observability."""
    joy: float = 0.0
    sadness: float = 0.0
    trust: float = 0.0
    irritation: float = 0.0
    attachment: float = 0.0
    shyness: float = 0.0
    curiosity: float = 0.0
    comfort: float = 0.0
    reaction: str = "calm_warmth"
    user_stance: str = "neutral"
    intensity: float = 0.5
    variance: float = 0.0
    primary_emotion: str = "calm_warmth"  # Backward-compatible alias
    valence: float = 0.0                 # Backward-compatible alias


def _finite_or(value: object, default: float) -> float:
    """Read a model number; NaN, infinities and junk fall back so they never clamp to an extreme."""
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    return number if math.isfinite(number) else default


class EmotionEngine:
    """
    Continuous rule-based & cognitive-affective engine that computes emotion deltas
    from Dual-Flag Matrix, Continuous Variance, Intensity, and 8 Emotional & Relational Channels.

    Calling update() mutates the EmotionState object in-place.
    The caller must commit the session.
    """

    BASELINES = {
        "joy": 0.15,
        "sadness": 0.00,
        "trust": 0.50,
        "irritation": 0.00,
        "attachment": 0.00,
        "shyness": 0.00,
        "curiosity": 0.10,
        "comfort": 0.50,
    }
    
    MAX_GAIN = {
        "joy": 0.15,
        "sadness": 0.20,
        "trust": 0.05,
        "irritation": 0.25,
        "attachment": 0.025,
        "shyness": 0.35,
        "curiosity": 0.30,
        "comfort": 0.25,
    }
    
    CAP = 1.0
    FLOOR = 0.0

    HALF_LIVES_SEC = {
        "joy": 2700.0,  # 45 minutes
        "sadness": 10800.0,  # 3 hours
        "trust": 604800.0,  # 7 days
        "irritation": 900.0,  # 15 minutes
        "attachment": float("inf"),  # the long-term bond has no passive decay
        "shyness": 900.0,  # 15 minutes
        "curiosity": 1800.0,  # 30 minutes
        "comfort": 7200.0,  # 2 hours
    }
    LN2 = 0.69314718056

    @classmethod
    def _decay_factors(cls, elapsed_sec: float) -> dict[str, float]:
        return {
            name: 1.0 if half_life == float("inf") else math.exp(-cls.LN2 / half_life * elapsed_sec)
            for name, half_life in cls.HALF_LIVES_SEC.items()
        }

    @staticmethod
    def _elapsed_sec(state: EmotionState, now_ms: int) -> float:
        if not state.updated_at or state.updated_at <= 0:
            return 0.0
        return max(0.0, (now_ms - state.updated_at) / 1000.0)

    @classmethod
    def decayed(cls, state: EmotionState, now_ms: int | None = None) -> EmotionState:
        """Return a copy decayed to now_ms; the input and its updated_at stay untouched."""
        now_ms = int(time.time() * 1000) if now_ms is None else now_ms
        elapsed_sec = cls._elapsed_sec(state, now_ms)
        factors = cls._decay_factors(elapsed_sec)
        relaxed = {
            name: cls.BASELINES[name] + (getattr(state, name) - cls.BASELINES[name]) * factor
            for name, factor in factors.items()
        }
        # Mood relaxes with the channels so a quarrel does not colour the next day (EMO-009).
        relaxed["mood_valence"] = decayed_mood(state.mood_valence, elapsed_sec)
        return replace(state, **relaxed)

    def update(
        self,
        state: "EmotionState",
        sentiment_analysis: dict | None = None,
        intensity: float | None = None,
        valence: float | None = None,
        primary_emotion: str | None = None,
        reaction: str | None = None,
        user_stance: str | None = None,
        variance: float | None = None,
        is_positive: bool = False,
        is_negative: bool = False,
        is_rude: bool = False,
        is_neutral: bool = False,
        chisa_sad: bool = False,
        chisa_happy: bool = False,
        chisa_annoyed: bool = False,
        chisa_flustered: bool = False,
        now_ms: int | None = None,
    ) -> EmotionDelta:
        """
        Apply emotion deltas based on RESONA ENGINE 3.0 Dual-Flag Matrix (reaction, user_stance, intensity, variance)
        with 100% backward compatibility for RESONA 2.0 (primary_emotion, valence, intensity) and legacy booleans.
        """
        self._fill_missing_channels(state)
        flags = _LegacyFlags(
            is_positive=is_positive,
            is_negative=is_negative,
            is_rude=is_rude,
            is_neutral=is_neutral,
            chisa_sad=chisa_sad,
            chisa_happy=chisa_happy,
            chisa_annoyed=chisa_annoyed,
            chisa_flustered=chisa_flustered,
        )
        signals = _with_sentiment(
            sentiment_analysis, _Signals(reaction, user_stance, intensity, variance)
        )
        if signals.reaction is None and primary_emotion is not None:
            signals = replace(signals, reaction=primary_emotion)
        if signals.variance is None and valence is not None:
            signals = replace(signals, variance=valence)
        if signals.reaction is None and signals.intensity is None:
            signals = _from_legacy_flags(flags)
        turn = _validated(signals, flags)

        delta = EmotionDelta(
            reaction=turn.reaction,
            user_stance=turn.stance,
            intensity=turn.intensity,
            variance=turn.variance,
            primary_emotion=turn.reaction,
            valence=turn.variance,
        )
        self._add_decay(state, delta, now_ms)
        self._add_turn(state, delta, turn, is_neutral)
        for name in EMOTION_DIMENSIONS:
            setattr(state, name, clamp(getattr(state, name) + getattr(delta, name)))
        self._log_update(state, turn)
        return delta

    @classmethod
    def _fill_missing_channels(cls, state: EmotionState) -> None:
        for name, baseline in cls.BASELINES.items():
            if getattr(state, name, None) is None:
                setattr(state, name, baseline)

    @classmethod
    def _add_decay(cls, state: EmotionState, delta: EmotionDelta, now_ms: int | None) -> None:
        """Homeostasis: channels drift back to baseline before this turn applies."""
        now_ms = int(time.time() * 1000) if now_ms is None else now_ms
        factors = cls._decay_factors(cls._elapsed_sec(state, now_ms))
        state.updated_at = now_ms
        for name, factor in factors.items():
            value, baseline = getattr(state, name), cls.BASELINES[name]
            setattr(delta, name, (baseline + (value - baseline) * factor) - value)

    @staticmethod
    def _add_turn(state: EmotionState, delta: EmotionDelta, turn: _Turn, is_neutral: bool) -> None:
        """Add this turn's stimulus, bond movement and inhibition on top of the decay."""
        synergy = RESONANCE_MATRIX.get((turn.stance, turn.reaction), {})
        pout_shield = _pout_shield(state, synergy, turn)
        _apply_stimulus(state, delta, synergy, turn)
        delta.trust += _trust_change(state, synergy, turn)
        if _attachment_withheld(synergy, turn, pout_shield):
            delta.attachment += _attachment_penalty(state, synergy, turn)
        else:
            delta.attachment += _attachment_gain(state, delta, synergy, turn, is_neutral)
        _cross_inhibit(state, delta, turn, pout_shield)
        delta.attachment -= _withdrawal_penalty(state, delta, turn, pout_shield)

    @staticmethod
    def _log_update(state: EmotionState, turn: _Turn) -> None:
        log.debug(
            "RESONA ENGINE 3.0 EmotionEngine update applied",
            reaction=turn.reaction,
            user_stance=turn.stance,
            intensity=f"{turn.intensity:.2f}",
            variance=f"{turn.variance:.2f}",
            **{name: f"{getattr(state, name):.3f}" for name in EMOTION_DIMENSIONS},
        )
