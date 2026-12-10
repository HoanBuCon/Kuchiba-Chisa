"""RESONA v2 relationship dynamics: bond gain, penalties and absence, all pure (EMO-001, EMO-008).

Trust and attachment move by behaviour acts, not by a model-scored intensity. Pace follows the
quality of each turn (act and strength), so a warm user bonds in days and a cold one in weeks; there
is no daily cap. A short-lived leaky bucket only damps spam inside one sitting, a negative ratio
softens a lone bad label, and a peak-based floor keeps an earned bond from vanishing in an absence.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.domain.entities.emotion import EmotionState
from app.domain.services.resona import acts

SECONDS_PER_HOUR = 3600.0
SECONDS_PER_DAY = 86_400.0

# Per-turn gain as (trust, attachment) before the strength factor. Sized so an average mix of
# acts bonds from the floor to T5/A5 in about a week; a warmer mix is several times faster.
BOND_GAINS: dict[str, tuple[float, float]] = {
    acts.LORE_QUESTION: (0.0016, 0.0016),
    acts.CHITCHAT: (0.0024, 0.0032),
    acts.TEASE: (0.0032, 0.0056),
    acts.AFFECTION: (0.0048, 0.0088),
    acts.CONFIDE_SAD: (0.0064, 0.0096),
    acts.VENT_OTHER: (0.0064, 0.0096),
    acts.GOOD_NEWS: (0.0032, 0.0056),
    acts.APOLOGY: (0.0016, 0.0016),
}
# Wider than the shared strength factors so a heartfelt turn is worth several faint ones.
GAIN_STRENGTH_FACTORS: dict[str, float] = {
    acts.Strength.LOW: 0.45,
    acts.Strength.MEDIUM: 1.0,
    acts.Strength.HIGH: 1.8,
}
# Per-turn penalty as (trust, attachment) before strength, irritation and ratio scaling.
BOND_PENALTIES: dict[str, tuple[float, float]] = {
    acts.RUDE: (0.04, 0.015),
    acts.BOUNDARY_PUSH: (0.02, 0.0),
}

# The bucket forgets within a sitting or two: it damps in-sitting spam but never limits a day.
BUCKET_CAPACITY_TRUST = 0.12
BUCKET_CAPACITY_ATTACHMENT = 0.22
BUCKET_HALF_LIFE_SEC = 1.5 * SECONDS_PER_HOUR
# Attachment follows trust: a stranger's warmth builds little closeness.
ATTACHMENT_TRUST_REFERENCE = 0.6
# Pure Q&A deepens each of trust and attachment only up to this level; chatting goes further.
NEUTRAL_CEILING = 0.68

IRRITATION_ESCALATION = 2.0
NEGATIVE_RATIO_ALPHA = 0.15
NEGATIVE_RATIO_REFERENCE = 0.35
NEGATIVE_RATIO_FLOOR = 0.2
REPAIR_IRRITATION_MIN = 0.2
REPAIR_TRUST_GAIN = 0.04
# Two negative acts within about six turns put the ratio here: a streak, not one bad line.
HOSTILE_RATIO = 0.25
# A sincere apology is a repair attempt (Gottman): it cuts the ratio to this share.
APOLOGY_RATIO_CARRY = 0.5

TURN_CAP_TRUST = 0.12
TURN_CAP_ATTACHMENT = 0.05

TRUST_BASELINE = 0.5
ABSENCE_GRACE_SEC = 72 * SECONDS_PER_HOUR
ATTACHMENT_FLOOR_SHARE = 0.6
ATTACHMENT_HALF_LIFE_SEC = 30 * SECONDS_PER_DAY
TRUST_FLOOR_SHARE = 0.7
TRUST_HALF_LIFE_SEC = 60 * SECONDS_PER_DAY
TRUST_HEAL_HALF_LIFE_SEC = 3 * SECONDS_PER_DAY


@dataclass(frozen=True)
class BondState:
    """The slice of an emotion row the relationship rules read and write."""

    trust: float = TRUST_BASELINE
    attachment: float = 0.0
    trust_peak: float = TRUST_BASELINE
    attachment_peak: float = 0.0
    bucket_trust: float = 0.0
    bucket_attachment: float = 0.0
    negative_ratio: float = 0.0


@dataclass(frozen=True)
class BondEvent:
    act: str | None
    strength: str
    irritation: float = 0.0
    mood_valence: float = 0.0


def in_conflict(negative_ratio: float, irritation: float, mood_valence: float) -> bool:
    """True while a quarrel is open, whether or not the fast irritation has cooled yet."""
    return (
        irritation > REPAIR_IRRITATION_MIN
        or negative_ratio >= HOSTILE_RATIO
        or mood_valence < 0.0
    )


def bond_from_state(state: EmotionState) -> BondState:
    return BondState(
        trust=state.trust,
        attachment=state.attachment,
        trust_peak=state.trust_peak,
        attachment_peak=state.attachment_peak,
        bucket_trust=state.bond_bucket_trust,
        bucket_attachment=state.bond_bucket_attachment,
        negative_ratio=state.negative_ratio,
    )


def elapsed_seconds(updated_at_ms: int, now_ms: int) -> float:
    """Seconds since the row was last written; a fresh row (no timestamp) has none elapsed."""
    if updated_at_ms <= 0:
        return 0.0
    return max(0.0, (now_ms - updated_at_ms) / 1000.0)


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def _halve(elapsed_sec: float, half_life_sec: float) -> float:
    return 0.5 ** (elapsed_sec / half_life_sec)


def trust_floor(trust_peak: float) -> float:
    return TRUST_BASELINE + TRUST_FLOOR_SHARE * max(0.0, trust_peak - TRUST_BASELINE)


def attachment_floor(attachment_peak: float) -> float:
    return ATTACHMENT_FLOOR_SHARE * attachment_peak


def _drifted_trust(bond: BondState, elapsed_sec: float) -> float:
    if bond.trust < TRUST_BASELINE:
        # A lost trust heals from the first second: anger cools without needing a grace period.
        keep = _halve(elapsed_sec, TRUST_HEAL_HALF_LIFE_SEC)
        return TRUST_BASELINE + (bond.trust - TRUST_BASELINE) * keep
    floor = trust_floor(bond.trust_peak)
    if bond.trust <= floor:
        return bond.trust
    lapse = max(0.0, elapsed_sec - ABSENCE_GRACE_SEC)
    return floor + (bond.trust - floor) * _halve(lapse, TRUST_HALF_LIFE_SEC)


def _drifted_attachment(bond: BondState, elapsed_sec: float) -> float:
    floor = attachment_floor(bond.attachment_peak)
    if bond.attachment <= floor:
        return bond.attachment
    lapse = max(0.0, elapsed_sec - ABSENCE_GRACE_SEC)
    return floor + (bond.attachment - floor) * _halve(lapse, ATTACHMENT_HALF_LIFE_SEC)


def decay_bond(bond: BondState, elapsed_sec: float) -> BondState:
    """The bond after an absence: no loss for 72 hours, then a drift toward the peak-based floor."""
    leak = _halve(elapsed_sec, BUCKET_HALF_LIFE_SEC)
    return BondState(
        trust=_drifted_trust(bond, elapsed_sec),
        attachment=_drifted_attachment(bond, elapsed_sec),
        trust_peak=bond.trust_peak,
        attachment_peak=bond.attachment_peak,
        bucket_trust=bond.bucket_trust * leak,
        bucket_attachment=bond.bucket_attachment * leak,
        negative_ratio=bond.negative_ratio,
    )


def gain_strength_factor(strength: str) -> float:
    return GAIN_STRENGTH_FACTORS.get(strength, GAIN_STRENGTH_FACTORS[acts.DEFAULT_STRENGTH])


def _through_bucket(gain: float, bucket: float, capacity: float) -> float:
    return gain * max(0.0, 1.0 - bucket / capacity)


def _below_ceiling(value: float, act: str | None) -> bool:
    return act != acts.LORE_QUESTION or value < NEUTRAL_CEILING


def _gains(bond: BondState, event: BondEvent) -> tuple[float, float]:
    """Trust and attachment gains this turn, after the bucket, ceiling and trust gate."""
    base = BOND_GAINS.get(event.act or "")
    if base is None:
        return 0.0, 0.0
    factor = gain_strength_factor(event.strength)
    gate = min(1.0, bond.trust / ATTACHMENT_TRUST_REFERENCE)
    trust = _through_bucket(base[0] * factor, bond.bucket_trust, BUCKET_CAPACITY_TRUST)
    attachment = _through_bucket(
        base[1] * factor * gate, bond.bucket_attachment, BUCKET_CAPACITY_ATTACHMENT
    )
    return (
        trust if _below_ceiling(bond.trust, event.act) else 0.0,
        attachment if _below_ceiling(bond.attachment, event.act) else 0.0,
    )


def negative_ratio_factor(negative_ratio: float) -> float:
    """Scale of a penalty: a lone bad label barely counts, a streak counts fully (Gottman 5:1)."""
    return _clamp(negative_ratio / NEGATIVE_RATIO_REFERENCE, NEGATIVE_RATIO_FLOOR, 1.0)


def _penalties(bond: BondState, event: BondEvent) -> tuple[float, float]:
    base = BOND_PENALTIES.get(event.act or "")
    if base is None:
        return 0.0, 0.0
    scale = (
        acts.strength_factor(event.strength)
        * (1.0 + IRRITATION_ESCALATION * _clamp(event.irritation))
        * negative_ratio_factor(bond.negative_ratio)
    )
    return base[0] * scale, base[1] * scale


def _is_repair(bond: BondState, event: BondEvent) -> bool:
    return event.act == acts.APOLOGY and in_conflict(
        bond.negative_ratio, event.irritation, event.mood_valence
    )


def _repair(bond: BondState, event: BondEvent) -> float:
    return REPAIR_TRUST_GAIN if _is_repair(bond, event) else 0.0


def _next_negative_ratio(bond: BondState, event: BondEvent) -> float:
    if _is_repair(bond, event):
        return bond.negative_ratio * APOLOGY_RATIO_CARRY
    observed = 1.0 if event.act in acts.NEGATIVE_ACTS else 0.0
    return bond.negative_ratio + NEGATIVE_RATIO_ALPHA * (observed - bond.negative_ratio)


def advance_bond(bond: BondState, event: BondEvent, elapsed_sec: float) -> BondState:
    """The bond after one turn that came elapsed_sec after the last one."""
    current = decay_bond(bond, elapsed_sec)
    trust_gain, attachment_gain = _gains(current, event)
    trust_loss, attachment_loss = _penalties(current, event)
    repair = _repair(current, event)
    trust_step = _clamp(trust_gain + repair - trust_loss, -TURN_CAP_TRUST, TURN_CAP_TRUST)
    attachment_step = _clamp(
        attachment_gain - attachment_loss, -TURN_CAP_ATTACHMENT, TURN_CAP_ATTACHMENT
    )
    trust = _clamp(current.trust + trust_step)
    attachment = _clamp(current.attachment + attachment_step)
    return BondState(
        trust=trust,
        attachment=attachment,
        trust_peak=max(current.trust_peak, trust),
        attachment_peak=max(current.attachment_peak, attachment),
        bucket_trust=current.bucket_trust + trust_gain,
        bucket_attachment=current.bucket_attachment + attachment_gain,
        negative_ratio=_next_negative_ratio(current, event),
    )
