"""Which behavioural posture Chisa takes: cause first, magnitude second (EMO-002, ADR-0010).

The legacy ladder read only how strong each channel was. The RESONA v3 picker first names the
cause family from the stored state (negative ratio, mood, irritation, sadness) and only then the
rung inside the family, so an insult and a tease, or Senpai's sadness and Chisa's own, no longer
share one rung. Everything here is state arithmetic: no message text is read.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum

from app.domain.entities.emotion import EmotionState
from app.domain.services.resona import relationship

# A user this warm toward Chisa gets the pout shield; below GUARDED_TRUST she stays reserved.
SHIELD_TRUST = 0.75
GUARDED_TRUST = 0.35
# A mood this low means Senpai has soured the conversation, whatever the fast channels say.
GUARDED_MOOD = -0.3
# Irritation bands: where a channel starts to colour the reply, then to dominate it.
MILD_IRRITATION = relationship.REPAIR_IRRITATION_MIN
MODERATE_IRRITATION = 0.40
STRONG_IRRITATION = 0.70
CALM_IRRITATION = 0.20
PEAK_IRRITATION = 0.25
# Trust bands: below COOL the displeasure turns formal, from COMPANION it turns into a pout.
COOL_TRUST = 0.50
COMPANION_TRUST = 0.60
CONFIDANT_TRUST = 0.70
# Attachment below this keeps a pouting user from being "coaxed" like a close one.
POUT_ATTACHMENT = 0.20
FRUSTRATION_ATTACHMENT = 0.05
FRUSTRATION_JOY = 0.30
# One bad act from a user this close is a lapse; the shield keeps it a light pout.
LONE_OFFENCE_TRUST = SHIELD_TRUST
# A ratio at or below this is the trace of an old insult, not a recent offence.
OFFENCE_TRACE_RATIO = 0.05
HOSTILE_RATIO = relationship.HOSTILE_RATIO
# From this sadness on, Senpai's sorrow reaches Chisa; strong sorrow needs a steadier tone.
EMPATHY_SADNESS = 0.25
STEADY_SADNESS = 0.60
# Legacy sadness rungs and dyad thresholds, kept so the pre-v3 ladder reads unchanged.
SORROW_SADNESS = 0.70
PENSIVE_SADNESS = 0.40
CONFIDING_SADNESS = 0.45
CALM_SADNESS = 0.30
PEAK_SADNESS = 0.35
GAP_MOE_SHYNESS = 0.80
GAP_MOE_ATTACHMENT = 0.65
FLUSTERED_JOY = 0.55
FLUSTERED_SHYNESS = 0.55
FLUSTERED_TRUST = 0.40
WONDER_COMFORT = 0.70
WONDER_CURIOSITY = 0.60
PEAK_ATTACHMENT = 0.88
PEAK_TRUST = 0.90
MILD_POUT_TRUST = 0.40
TENSE_COMFORT = 0.30
BLUSH_JOY = 0.60
BLUSH_SHYNESS = 0.25
CHEERFUL_JOY = 0.50
SHY_BLUSH_SHYNESS = 0.55
HYPER_CURIOSITY = 0.85
CURIOUS_CURIOSITY = 0.60
ZEN_COMFORT = 0.85
COZY_COMFORT = 0.60


class Kind(StrEnum):
    """The directive header tag."""

    DYAD = "DYAD EMOTION"
    PEAK = "RELATIONSHIP PEAK"
    DEFENSE = "DEFENSE DIRECTIVE"
    EMOTIONAL = "EMOTIONAL DIRECTIVE"
    BASELINE = "BEHAVIORAL BASELINE"


class Family(StrEnum):
    """The cause of the posture, in the order the picker asks about them."""

    HOSTILE = "hostile"
    LONE_OFFENCE = "lone_offence"
    EMPATHIC = "empathic"
    PLAYFUL = "playful"
    PEAK = "peak"
    POSITIVE = "positive"
    CALM = "calm"
    GUARDED = "guarded"
    HURT_RESIDUE = "hurt_residue"
    BASELINE = "baseline"


class Rung(StrEnum):
    """One directive; the value is the title in its header."""

    SWEET_GAP_MOE = "Sweet Gap Moe"
    VULNERABLE_CONFIDING = "Vulnerable Confiding"
    AFFECTIONATE_POUT = "Affectionate Pout"
    FLUSTERED_SWEETNESS = "Flustered Sweetness"
    RELAXED_WONDER = "Relaxed Wonder"
    PEAK = "Gắn bó trọn vẹn (A5/T5)"
    EXTREME_FURY = "Extreme Fury & Cold Boundary Shield"
    SEVERE_INDIGNATION = "Severe Indignation & Cold Reproach"
    POUTING_FRUSTRATION = "Pouting Frustration"
    DISTANT_DISPLEASURE = "Distant Displeasure"
    MILD_PLAYFUL_POUT = "Mild Playful Pout"
    MILD_ANNOYANCE = "Mild Annoyance"
    GUARDED_SUSPICION = "Guarded Suspicion (T1)"
    DEEP_SORROW = "Deep Sorrow & Heartbreak"
    PENSIVE_MELANCHOLY = "Pensive Melancholy"
    OVERWHELMED_TENSE = "Overwhelmed & Tense (S1)"
    JOYFUL_BLUSH = "Joyful Blush & Sweet Fondness"
    CHEERFUL_BRIGHT = "Cheerful & Bright"
    SHY_BLUSH = "Shy Blush & Logic Masking (B3)"
    HYPER_EXCITED = "Hyper-Excited Intellectual Explorer (C4)"
    CURIOUS_INTEREST = "Curious Intellectual Interest (C2/C3)"
    SANCTUARY_ZEN = "Absolute Havoc Sanctuary Zen (S4)"
    COZY_WARMTH = "Cozy Warmth (S3)"
    CLASSIC_KUUDERE = "Classic Kuudere"
    HURT_WITHDRAWAL = "Hurt Withdrawal"
    TENDER_CONCERN = "Tender Concern"
    STEADY_PRESENCE = "Steady Presence"


class DirectiveKey(StrEnum):
    """Stored identity of a directive (`last_directive`), independent of its wording.

    Member names mirror `Rung`; values are already persisted, so never change one.
    """

    SWEET_GAP_MOE = "dyad:sweet_gap_moe"
    VULNERABLE_CONFIDING = "dyad:vulnerable_confiding"
    AFFECTIONATE_POUT = "dyad:affectionate_pout"
    FLUSTERED_SWEETNESS = "dyad:flustered_sweetness"
    RELAXED_WONDER = "dyad:relaxed_wonder"
    PEAK = "peak:g_n_b_tr_n_v_n_a5_t5"
    EXTREME_FURY = "def:extreme_fury_cold_boundary_s"
    SEVERE_INDIGNATION = "def:severe_indignation_cold_repr"
    POUTING_FRUSTRATION = "emo:pouting_frustration"
    DISTANT_DISPLEASURE = "def:distant_displeasure"
    MILD_PLAYFUL_POUT = "emo:mild_playful_pout"
    MILD_ANNOYANCE = "emo:mild_annoyance"
    GUARDED_SUSPICION = "def:guarded_suspicion_t1"
    DEEP_SORROW = "emo:deep_sorrow_heartbreak"
    PENSIVE_MELANCHOLY = "emo:pensive_melancholy"
    OVERWHELMED_TENSE = "emo:overwhelmed_tense_s1"
    JOYFUL_BLUSH = "emo:joyful_blush_sweet_fondness"
    CHEERFUL_BRIGHT = "emo:cheerful_bright"
    SHY_BLUSH = "emo:shy_blush_logic_masking_b3"
    HYPER_EXCITED = "emo:hyper_excited_intellectual_e"
    CURIOUS_INTEREST = "emo:curious_intellectual_interes"
    SANCTUARY_ZEN = "emo:absolute_havoc_sanctuary_zen"
    COZY_WARMTH = "emo:cozy_warmth_s3"
    CLASSIC_KUUDERE = "base:classic_kuudere"
    HURT_WITHDRAWAL = "def:hurt_withdrawal"
    TENDER_CONCERN = "emo:tender_concern"
    STEADY_PRESENCE = "emo:steady_presence"


_DYADS = frozenset(
    {
        Rung.SWEET_GAP_MOE,
        Rung.VULNERABLE_CONFIDING,
        Rung.AFFECTIONATE_POUT,
        Rung.FLUSTERED_SWEETNESS,
        Rung.RELAXED_WONDER,
    }
)
_DEFENSES = frozenset(
    {
        Rung.EXTREME_FURY,
        Rung.SEVERE_INDIGNATION,
        Rung.DISTANT_DISPLEASURE,
        Rung.GUARDED_SUSPICION,
        Rung.HURT_WITHDRAWAL,
    }
)


def kind_of(rung: Rung) -> Kind:
    """The header tag a rung is rendered under."""
    if rung in _DYADS:
        return Kind.DYAD
    if rung in _DEFENSES:
        return Kind.DEFENSE
    if rung is Rung.PEAK:
        return Kind.PEAK
    if rung is Rung.CLASSIC_KUUDERE:
        return Kind.BASELINE
    return Kind.EMOTIONAL


@dataclass(frozen=True)
class Posture:
    """The chosen directive and the cause family it belongs to."""

    family: Family
    rung: Rung

    @property
    def kind(self) -> Kind:
        return kind_of(self.rung)

    @property
    def title(self) -> str:
        return self.rung.value

    @property
    def key(self) -> DirectiveKey:
        return DirectiveKey[self.rung.name]

    @property
    def mutes_circadian(self) -> bool:
        """A sweet time-of-day tone would contradict a hostile or strongly empathic posture."""
        return self.family is Family.HOSTILE or self.rung is Rung.STEADY_PRESENCE


@dataclass(frozen=True)
class Snapshot:
    """The channels a rule reads, with the entity's defaults filled in for missing values."""

    trust: float
    attachment: float
    joy: float
    sadness: float
    irritation: float
    shyness: float
    curiosity: float
    comfort: float
    negative_ratio: float
    mood_valence: float

    @classmethod
    def of(cls, emotion: EmotionState) -> Snapshot:
        def read(name: str, default: float) -> float:
            value = getattr(emotion, name, None)
            return default if value is None else float(value)

        return cls(
            trust=read("trust", 0.50),
            attachment=read("attachment", 0.00),
            joy=read("joy", 0.15),
            sadness=read("sadness", 0.00),
            irritation=read("irritation", 0.00),
            shyness=read("shyness", 0.00),
            curiosity=read("curiosity", 0.10),
            comfort=read("comfort", 0.50),
            negative_ratio=read("negative_ratio", 0.00),
            mood_valence=read("mood_valence", 0.00),
        )

    @property
    def hostile(self) -> bool:
        """Senpai is on a streak of offences, or the mood has turned against him."""
        streak = self.negative_ratio >= HOSTILE_RATIO and self.irritation >= MILD_IRRITATION
        return streak or self.mood_valence <= GUARDED_MOOD

    @property
    def lone_offence(self) -> bool:
        recent = OFFENCE_TRACE_RATIO < self.negative_ratio < HOSTILE_RATIO
        return recent and self.irritation >= MILD_IRRITATION

    @property
    def playful(self) -> bool:
        return self.irritation >= MILD_IRRITATION and not self.hostile and not self.lone_offence

    @property
    def empathic(self) -> bool:
        return self.sadness >= EMPATHY_SADNESS and self.negative_ratio < HOSTILE_RATIO

    @property
    def hurt_residue(self) -> bool:
        return self.sadness >= EMPATHY_SADNESS and self.negative_ratio >= HOSTILE_RATIO


Predicate = Callable[[Snapshot], bool]
Rule = tuple[Rung, Predicate]

# ── Conditions shared by the legacy ladder and the v3 families ─────────────────


def _sweet_gap(s: Snapshot) -> bool:
    return (
        s.shyness >= GAP_MOE_SHYNESS
        and s.attachment >= GAP_MOE_ATTACHMENT
        and s.irritation < PEAK_IRRITATION
        and s.sadness < PEAK_SADNESS
    )


def _confiding(s: Snapshot) -> bool:
    return (
        s.sadness >= CONFIDING_SADNESS
        and s.trust >= CONFIDANT_TRUST
        and s.irritation < PEAK_IRRITATION
    )


def _affectionate_pout(s: Snapshot) -> bool:
    return (
        MODERATE_IRRITATION <= s.irritation < STRONG_IRRITATION
        and s.trust >= COMPANION_TRUST
        and s.attachment >= POUT_ATTACHMENT
    )


def _flustered(s: Snapshot) -> bool:
    return (
        s.joy >= FLUSTERED_JOY
        and s.shyness >= FLUSTERED_SHYNESS
        and s.irritation < CALM_IRRITATION
        and s.sadness < CALM_SADNESS
        and s.trust >= FLUSTERED_TRUST
    )


def _relaxed_wonder(s: Snapshot) -> bool:
    return (
        s.comfort >= WONDER_COMFORT
        and s.curiosity >= WONDER_CURIOSITY
        and s.irritation < CALM_IRRITATION
        and s.sadness < CALM_SADNESS
    )


def _peak(s: Snapshot) -> bool:
    return (
        s.attachment >= PEAK_ATTACHMENT
        and s.trust >= PEAK_TRUST
        and s.irritation < PEAK_IRRITATION
        and s.sadness < PEAK_SADNESS
    )


def _fury(s: Snapshot) -> bool:
    return s.irritation >= STRONG_IRRITATION and s.trust < COOL_TRUST


def _indignation(s: Snapshot) -> bool:
    return s.irritation >= STRONG_IRRITATION


def _frustration(s: Snapshot) -> bool:
    open_to_closeness = s.attachment >= FRUSTRATION_ATTACHMENT or s.joy >= FRUSTRATION_JOY
    return s.irritation >= MODERATE_IRRITATION and s.trust >= COOL_TRUST and open_to_closeness


def _distant(s: Snapshot) -> bool:
    return s.irritation >= MODERATE_IRRITATION


def _mild_pout(s: Snapshot) -> bool:
    return s.irritation >= MILD_IRRITATION and s.trust >= MILD_POUT_TRUST


def _mild_annoyance(s: Snapshot) -> bool:
    return s.irritation >= MILD_IRRITATION


def _guarded(s: Snapshot) -> bool:
    return s.trust < GUARDED_TRUST


def _sorrow(s: Snapshot) -> bool:
    return s.sadness >= SORROW_SADNESS


def _pensive(s: Snapshot) -> bool:
    return s.sadness >= PENSIVE_SADNESS


def _overwhelmed(s: Snapshot) -> bool:
    return s.comfort < TENSE_COMFORT


def _joyful_blush(s: Snapshot) -> bool:
    return s.joy >= BLUSH_JOY and s.shyness >= BLUSH_SHYNESS


def _cheerful(s: Snapshot) -> bool:
    return s.joy >= CHEERFUL_JOY


def _shy_blush(s: Snapshot) -> bool:
    return s.shyness >= SHY_BLUSH_SHYNESS


def _hyper_excited(s: Snapshot) -> bool:
    return s.curiosity >= HYPER_CURIOSITY


def _curious(s: Snapshot) -> bool:
    return s.curiosity >= CURIOUS_CURIOSITY


def _zen(s: Snapshot) -> bool:
    return s.comfort >= ZEN_COMFORT


def _cozy(s: Snapshot) -> bool:
    return s.comfort >= COZY_COMFORT


def _always(_: Snapshot) -> bool:
    return True


def _first_match(rules: tuple[Rule, ...], snapshot: Snapshot) -> Rung | None:
    return next((rung for rung, applies in rules if applies(snapshot)), None)


# The pre-v3 ladder, in its original evaluation order (flags off must not change a word).
_LEGACY_RULES: tuple[Rule, ...] = (
    (Rung.SWEET_GAP_MOE, _sweet_gap),
    (Rung.VULNERABLE_CONFIDING, _confiding),
    (Rung.AFFECTIONATE_POUT, _affectionate_pout),
    (Rung.FLUSTERED_SWEETNESS, _flustered),
    (Rung.RELAXED_WONDER, _relaxed_wonder),
    (Rung.PEAK, _peak),
    (Rung.EXTREME_FURY, _fury),
    (Rung.SEVERE_INDIGNATION, _indignation),
    (Rung.POUTING_FRUSTRATION, _frustration),
    (Rung.DISTANT_DISPLEASURE, _distant),
    (Rung.MILD_PLAYFUL_POUT, _mild_pout),
    (Rung.MILD_ANNOYANCE, _mild_annoyance),
    (Rung.GUARDED_SUSPICION, _guarded),
    (Rung.DEEP_SORROW, _sorrow),
    (Rung.PENSIVE_MELANCHOLY, _pensive),
    (Rung.OVERWHELMED_TENSE, _overwhelmed),
    (Rung.JOYFUL_BLUSH, _joyful_blush),
    (Rung.CHEERFUL_BRIGHT, _cheerful),
    (Rung.SHY_BLUSH, _shy_blush),
    (Rung.HYPER_EXCITED, _hyper_excited),
    (Rung.CURIOUS_INTEREST, _curious),
    (Rung.SANCTUARY_ZEN, _zen),
    (Rung.COZY_WARMTH, _cozy),
    (Rung.CLASSIC_KUUDERE, _always),
)

_POSITIVE_RULES: tuple[Rule, ...] = (
    (Rung.SWEET_GAP_MOE, _sweet_gap),
    (Rung.FLUSTERED_SWEETNESS, _flustered),
    (Rung.JOYFUL_BLUSH, _joyful_blush),
    (Rung.CHEERFUL_BRIGHT, _cheerful),
    (Rung.SHY_BLUSH, _shy_blush),
)
_CALM_RULES: tuple[Rule, ...] = (
    (Rung.RELAXED_WONDER, _relaxed_wonder),
    (Rung.HYPER_EXCITED, _hyper_excited),
    (Rung.CURIOUS_INTEREST, _curious),
    (Rung.SANCTUARY_ZEN, _zen),
    (Rung.COZY_WARMTH, _cozy),
)


def legacy_rung(emotion: EmotionState) -> Rung:
    """The rung the pre-v3 magnitude ladder picks; kept verbatim for flags-off turns."""
    rung = _first_match(_LEGACY_RULES, Snapshot.of(emotion))
    return rung if rung is not None else Rung.CLASSIC_KUUDERE


def legacy_posture(emotion: EmotionState) -> Posture:
    """The legacy ladder has no cause families; BASELINE stands for "not asked"."""
    return Posture(Family.BASELINE, legacy_rung(emotion))


# ── The v3 picker: family by cause, rung by magnitude ──────────────────────────


def _anger_rung(felt: Snapshot) -> Rung:
    if felt.irritation >= STRONG_IRRITATION:
        return Rung.SEVERE_INDIGNATION if felt.trust >= COOL_TRUST else Rung.EXTREME_FURY
    if felt.irritation >= MODERATE_IRRITATION:
        return Rung.HURT_WITHDRAWAL if felt.trust >= COOL_TRUST else Rung.DISTANT_DISPLEASURE
    return Rung.MILD_ANNOYANCE


def _hostile(own: Snapshot, felt: Snapshot) -> Rung | None:
    return _anger_rung(felt) if own.hostile else None


def _lone_offence(own: Snapshot, felt: Snapshot) -> Rung | None:
    if not own.lone_offence:
        return None
    return Rung.MILD_PLAYFUL_POUT if felt.trust >= LONE_OFFENCE_TRUST else Rung.MILD_ANNOYANCE


def _empathic(own: Snapshot, _felt: Snapshot) -> Rung | None:
    if not own.empathic:
        return None
    strong = own.sadness >= STEADY_SADNESS or own.trust >= CONFIDANT_TRUST
    return Rung.STEADY_PRESENCE if strong else Rung.TENDER_CONCERN


def _playful(own: Snapshot, felt: Snapshot) -> Rung | None:
    if not own.playful:
        return None
    if _guarded(felt):
        return Rung.GUARDED_SUSPICION
    if felt.irritation < MODERATE_IRRITATION:
        return Rung.MILD_PLAYFUL_POUT
    if _affectionate_pout(felt):
        return Rung.AFFECTIONATE_POUT
    return Rung.POUTING_FRUSTRATION


def _peak_family(_own: Snapshot, felt: Snapshot) -> Rung | None:
    return Rung.PEAK if _peak(felt) else None


def _positive(_own: Snapshot, felt: Snapshot) -> Rung | None:
    return _first_match(_POSITIVE_RULES, felt)


def _calm(_own: Snapshot, felt: Snapshot) -> Rung | None:
    return _first_match(_CALM_RULES, felt)


def _guarded_baseline(_own: Snapshot, felt: Snapshot) -> Rung | None:
    return Rung.GUARDED_SUSPICION if _guarded(felt) else None


def _hurt_residue(own: Snapshot, _felt: Snapshot) -> Rung | None:
    return Rung.PENSIVE_MELANCHOLY if own.hurt_residue else None


Chooser = Callable[[Snapshot, Snapshot], "Rung | None"]

_FAMILIES: tuple[tuple[Family, Chooser], ...] = (
    (Family.HOSTILE, _hostile),
    (Family.LONE_OFFENCE, _lone_offence),
    (Family.EMPATHIC, _empathic),
    (Family.PLAYFUL, _playful),
    (Family.PEAK, _peak_family),
    (Family.POSITIVE, _positive),
    (Family.CALM, _calm),
    (Family.GUARDED, _guarded_baseline),
    (Family.HURT_RESIDUE, _hurt_residue),
)


def pick_posture(emotion: EmotionState) -> Posture:
    """The posture for this state; in a guild the family follows the speaker's own state.

    `emotion.read.speaker` holds the speaker's personal channels when `emotion` blends in the
    room, so a bystander never inherits another member's hostility; the room only shades the
    magnitudes.
    """
    own = Snapshot.of(emotion.read.speaker if emotion.read.speaker is not None else emotion)
    felt = Snapshot.of(emotion)
    for family, choose in _FAMILIES:
        rung = choose(own, felt)
        if rung is not None:
            return Posture(family, rung)
    return Posture(Family.BASELINE, Rung.CLASSIC_KUUDERE)
