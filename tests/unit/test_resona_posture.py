"""EMO-002, ADR-0010: the cause-first posture picker, its dynamics fixes and the flags-off pin."""

from __future__ import annotations

import hashlib
import random
from collections.abc import Sequence
from dataclasses import fields, replace
from datetime import datetime
from uuid import UUID, uuid4

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.domain.entities.emotion import EMOTION_DIMENSIONS, EmotionMutation, EmotionState
from app.domain.services.emotion_engine import EmotionEngine
from app.domain.services.resona import acts, mood, relationship
from app.domain.services.resona.intimacy import IntimacyTier, intimacy_tier
from app.domain.services.resona.posture import (
    Family,
    Kind,
    Posture,
    Rung,
    legacy_rung,
    pick_posture,
)
from app.domain.services.resona.turn_update import build_mutation, hold_for_read, pick_directive
from app.domain.services.state_manager import _POSTURE_MOODS, StateManager

NOW_MS = 1_700_000_000_000
NOON = datetime(2026, 1, 1, 12, 0)
MIDNIGHT = datetime(2026, 1, 1, 23, 30)
ENGINE = EmotionEngine()
unit = st.floats(min_value=0.0, max_value=1.0, allow_nan=False)
GAP = 75.0


def _state(**values) -> EmotionState:
    return EmotionState(user_id=uuid4(), updated_at=NOW_MS, **values).read_with(posture_rules=True)


def _rung(**values) -> Rung:
    return pick_posture(_state(**values)).rung


# ── Every family and rung is reachable, in priority order ─────────────────────

REACHABLE = [
    (dict(negative_ratio=0.4, irritation=0.3, trust=0.8), Family.HOSTILE, Rung.MILD_ANNOYANCE),
    (dict(negative_ratio=0.4, irritation=0.5, trust=0.8), Family.HOSTILE, Rung.HURT_WITHDRAWAL),
    (dict(negative_ratio=0.4, irritation=0.5, trust=0.3), Family.HOSTILE, Rung.DISTANT_DISPLEASURE),
    (dict(negative_ratio=0.4, irritation=0.8, trust=0.8), Family.HOSTILE, Rung.SEVERE_INDIGNATION),
    (dict(negative_ratio=0.4, irritation=0.8, trust=0.3), Family.HOSTILE, Rung.EXTREME_FURY),
    (dict(mood_valence=-0.5), Family.HOSTILE, Rung.MILD_ANNOYANCE),
    (
        dict(negative_ratio=0.15, irritation=0.3, trust=0.8),
        Family.LONE_OFFENCE,
        Rung.MILD_PLAYFUL_POUT,
    ),
    (
        dict(negative_ratio=0.15, irritation=0.3, trust=0.6),
        Family.LONE_OFFENCE,
        Rung.MILD_ANNOYANCE,
    ),
    (dict(sadness=0.4, trust=0.5), Family.EMPATHIC, Rung.TENDER_CONCERN),
    (dict(sadness=0.7, trust=0.5), Family.EMPATHIC, Rung.STEADY_PRESENCE),
    (dict(sadness=0.4, trust=0.8), Family.EMPATHIC, Rung.STEADY_PRESENCE),
    (dict(irritation=0.3, trust=0.6), Family.PLAYFUL, Rung.MILD_PLAYFUL_POUT),
    (dict(irritation=0.5, trust=0.7, attachment=0.3), Family.PLAYFUL, Rung.AFFECTIONATE_POUT),
    (dict(irritation=0.5, trust=0.55, attachment=0.3), Family.PLAYFUL, Rung.POUTING_FRUSTRATION),
    (dict(irritation=0.8, trust=0.7), Family.PLAYFUL, Rung.POUTING_FRUSTRATION),
    (dict(irritation=0.5, trust=0.2), Family.PLAYFUL, Rung.GUARDED_SUSPICION),
    (dict(trust=0.95, attachment=0.95), Family.PEAK, Rung.PEAK),
    (dict(shyness=0.85, attachment=0.7), Family.POSITIVE, Rung.SWEET_GAP_MOE),
    (dict(joy=0.6, shyness=0.6, trust=0.6), Family.POSITIVE, Rung.FLUSTERED_SWEETNESS),
    (dict(joy=0.65, shyness=0.3), Family.POSITIVE, Rung.JOYFUL_BLUSH),
    (dict(joy=0.55), Family.POSITIVE, Rung.CHEERFUL_BRIGHT),
    (dict(shyness=0.6), Family.POSITIVE, Rung.SHY_BLUSH),
    (dict(comfort=0.75, curiosity=0.65), Family.CALM, Rung.RELAXED_WONDER),
    (dict(curiosity=0.9), Family.CALM, Rung.HYPER_EXCITED),
    (dict(curiosity=0.65), Family.CALM, Rung.CURIOUS_INTEREST),
    (dict(comfort=0.9), Family.CALM, Rung.SANCTUARY_ZEN),
    (dict(comfort=0.65), Family.CALM, Rung.COZY_WARMTH),
    (dict(trust=0.2), Family.GUARDED, Rung.GUARDED_SUSPICION),
    (dict(sadness=0.5, negative_ratio=0.4), Family.HURT_RESIDUE, Rung.PENSIVE_MELANCHOLY),
    (dict(), Family.BASELINE, Rung.CLASSIC_KUUDERE),
]


@pytest.mark.parametrize(("values", "family", "rung"), REACHABLE)
def test_every_family_and_rung_is_reachable(values, family, rung) -> None:
    posture = pick_posture(_state(**values))
    assert (posture.family, posture.rung) == (family, rung)


def test_the_table_covers_every_family_and_every_automatically_picked_rung() -> None:
    assert {family for _, family, _ in REACHABLE} == set(Family)
    parked = {Rung.VULNERABLE_CONFIDING, Rung.DEEP_SORROW, Rung.OVERWHELMED_TENSE}
    assert {rung for _, _, rung in REACHABLE} == set(Rung) - parked


def test_the_parked_rungs_are_never_picked_automatically() -> None:
    rng = random.Random(7)
    parked = {Rung.VULNERABLE_CONFIDING, Rung.DEEP_SORROW, Rung.OVERWHELMED_TENSE}
    for _ in range(3000):
        state = _state(**{name: rng.random() for name in EMOTION_DIMENSIONS})
        state.negative_ratio, state.mood_valence = rng.random(), rng.uniform(-1, 1)
        assert pick_posture(state).rung not in parked


def test_the_parked_texts_stay_in_code() -> None:
    for rung in (Rung.VULNERABLE_CONFIDING, Rung.DEEP_SORROW, Rung.OVERWHELMED_TENSE):
        text = StateManager._render(Posture(Family.BASELINE, rung), True)
        assert rung.value in text


def test_hostility_beats_a_dyad_and_a_good_mood() -> None:
    state = _state(negative_ratio=0.4, irritation=0.5, trust=0.95, attachment=0.7, joy=0.7)
    assert pick_posture(state).family is Family.HOSTILE


def test_empathy_beats_the_newcomer_suspicion() -> None:
    posture = pick_posture(_state(sadness=0.5, trust=0.25))
    assert (posture.family, posture.rung) == (Family.EMPATHIC, Rung.TENDER_CONCERN)


def test_joy_beats_relaxed_wonder() -> None:
    assert _rung(joy=0.8, comfort=0.8, curiosity=0.7) is Rung.CHEERFUL_BRIGHT


def test_a_lone_offence_beats_empathy() -> None:
    state = _state(negative_ratio=0.15, irritation=0.3, trust=0.8, sadness=0.5)
    assert pick_posture(state).family is Family.LONE_OFFENCE


def test_an_old_insult_leaves_only_a_trace_and_a_tease_stays_playful() -> None:
    state = _state(negative_ratio=0.03, irritation=0.3, trust=0.6)
    assert pick_posture(state).family is Family.PLAYFUL


# ── The picker never reads a pout when a streak is on ─────────────────────────


@settings(max_examples=300, deadline=None)
@given(unit, unit, unit, unit, unit, st.floats(0.25, 1.0), st.floats(0.2, 1.0))
def test_a_streak_with_irritation_is_always_the_hostile_family(
    trust, attachment, joy, shyness, sadness, ratio, irritation
) -> None:
    state = _state(
        trust=trust,
        attachment=attachment,
        joy=joy,
        shyness=shyness,
        sadness=sadness,
        negative_ratio=ratio,
        irritation=irritation,
    )
    posture = pick_posture(state)
    assert posture.family is Family.HOSTILE
    assert posture.rung not in {Rung.AFFECTIONATE_POUT, Rung.MILD_PLAYFUL_POUT}


@settings(max_examples=300, deadline=None)
@given(unit, unit, unit, unit, unit, unit, unit, unit, st.floats(0, 1), st.floats(-1, 1))
def test_the_picker_is_total_and_its_kind_matches_its_header(
    trust, attachment, joy, shyness, sadness, irritation, curiosity, comfort, ratio, valence
) -> None:
    state = _state(
        trust=trust,
        attachment=attachment,
        joy=joy,
        shyness=shyness,
        sadness=sadness,
        irritation=irritation,
        curiosity=curiosity,
        comfort=comfort,
        negative_ratio=ratio,
        mood_valence=valence,
    )
    posture = pick_posture(state)
    text = pick_directive(state)
    assert f"[{posture.kind.value}: {posture.title}]" in text
    assert mood.directive_key(text).split(":")[0] in {"dyad", "peak", "def", "emo", "base"}


# ── Replay of scripted acts through the real turn code (no LLM) ───────────────


def _store(stored: EmotionState, m: EmotionMutation, updated_at: int) -> EmotionState:
    def clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
        return max(low, min(high, value))

    values = {n: clamp(getattr(stored, n) + getattr(m, n)) for n in EMOTION_DIMENSIONS}
    for name in ("bond_bucket_trust", "bond_bucket_attachment", "negative_ratio"):
        values[name] = clamp(getattr(stored, name) + getattr(m, name))
    values["mood_valence"] = clamp(stored.mood_valence + m.mood_valence, -1.0, 1.0)
    for name in ("trust_peak", "attachment_peak"):
        if getattr(m, name) is not None:
            values[name] = max(getattr(stored, name), getattr(m, name))
    if m.last_directive is not None:
        values["last_directive"] = m.last_directive
    for name in ("reunion_absence_hours", "reunion_messages"):
        if getattr(m, name) is not None:
            values[name] = getattr(m, name)
    values["updated_at"] = max(stored.updated_at, updated_at)
    return replace(stored, **values)


def _replay(start: dict, turns: Sequence[tuple[str, str, float]]) -> list[EmotionState]:
    """The view each turn's prompt would read, in order."""
    now = NOW_MS
    state = EmotionState(user_id=UUID(int=0), updated_at=now, **start)
    views = []
    for act, strength, gap in turns:
        now += int(gap * 1000)
        views.append(hold_for_read(ENGINE.decayed(state, now)))
        stored = replace(state)
        m = build_mutation(
            ENGINE,
            state,
            {"user_act": act, "strength": strength},
            relationship_on=True,
            mood_on=True,
            appraisal_on=True,
            message="x",
            now_ms=now,
        )
        state = _store(stored, m, state.updated_at)
    views.append(hold_for_read(ENGINE.decayed(state, now)))
    return views


CLOSE = {"trust": 0.95, "attachment": 0.95, "trust_peak": 0.95, "attachment_peak": 0.95}
RUDE = ("rude", "medium", GAP)
WARM = [("affection", "medium", GAP)] * 3
NEUTRAL = [("chitchat", "medium", GAP)]


def test_a_single_insult_from_a_very_close_user_keeps_the_mild_pout_shield() -> None:
    views = _replay(CLOSE, [*WARM, RUDE])
    assert pick_posture(views[-1]).rung is Rung.MILD_PLAYFUL_POUT
    assert pick_posture(views[-1]).family is Family.LONE_OFFENCE


@pytest.mark.parametrize("opening", [WARM, NEUTRAL, []], ids=["warm", "neutral", "cold-start"])
def test_the_hostile_gate_opens_by_the_third_insult(opening) -> None:
    views = _replay(CLOSE, [*opening, RUDE, RUDE, RUDE])
    for view in views[-2:]:
        assert pick_posture(view).family is Family.HOSTILE
    assert pick_posture(views[-1]).rung is Rung.HURT_WITHDRAWAL


def test_a_hostile_streak_drops_the_intimacy_tier_but_a_lone_insult_does_not() -> None:
    lone = _replay(CLOSE, [*WARM, RUDE])[-1]
    streak = _replay(CLOSE, [*WARM, RUDE, RUDE, RUDE])[-1]
    assert intimacy_tier(lone) is IntimacyTier.K3
    assert intimacy_tier(streak) < IntimacyTier.K3


def test_confiding_leads_to_empathy_not_to_chisas_own_sorrow() -> None:
    views = _replay({"trust": 0.6, "attachment": 0.4}, [("confide_sad", "high", GAP)] * 6)
    families = {pick_posture(view).family for view in views[2:]}
    rungs = {pick_posture(view).rung for view in views}
    assert families == {Family.EMPATHIC}
    assert not rungs & {Rung.DEEP_SORROW, Rung.VULNERABLE_CONFIDING, Rung.PENSIVE_MELANCHOLY}


def test_a_newcomer_who_says_he_is_sad_gets_care_not_suspicion() -> None:
    views = _replay({"trust": 0.3, "attachment": 0.0}, [("confide_sad", "high", GAP)] * 3)
    assert pick_posture(views[-1]).family is Family.EMPATHIC


@pytest.mark.parametrize("act", [acts.CONFIDE_SAD, acts.VENT_OTHER])
def test_confiding_never_lowers_the_intimacy_tier(act) -> None:
    start = {"trust": 0.8, "attachment": 0.6}
    views = _replay(start, [(act, "high", GAP)] * 6)
    assert {intimacy_tier(view) for view in views} == {IntimacyTier.K2}


def test_teasing_a_newcomer_stays_reserved_not_cold() -> None:
    views = _replay({"trust": 0.25, "attachment": 0.0}, [("tease", "medium", GAP)] * 5)
    assert {pick_posture(view).rung for view in views} == {Rung.GUARDED_SUSPICION}


def test_teasing_at_mid_trust_keeps_the_intimacy_tier() -> None:
    views = _replay({"trust": 0.6, "attachment": 0.3}, [("tease", "medium", GAP)] * 6)
    assert {intimacy_tier(view) for view in views[:5]} == {IntimacyTier.K1}


def test_good_news_reads_as_cheerful_not_as_curiosity() -> None:
    views = _replay({"trust": 0.6, "attachment": 0.4}, [("good_news", "high", GAP)] * 4)
    assert pick_posture(views[-1]).rung is Rung.CHEERFUL_BRIGHT


# ── Mood decays on read, and an apology repairs the episode ────────────────────


def test_mood_decays_with_the_channels_when_the_state_is_read() -> None:
    state = _state(mood_valence=-0.6)
    day_later = ENGINE.decayed(state, NOW_MS + 24 * 3600 * 1000)
    assert day_later.mood_valence == pytest.approx(mood.decayed_mood(-0.6, 24 * 3600))
    assert day_later.mood_valence > mood.MOOD_BASELINE - 0.1
    assert intimacy_tier(replace(day_later, trust=0.8, attachment=0.6)) is IntimacyTier.K2


def test_an_apology_after_a_pause_still_repairs_trust_and_halves_the_ratio() -> None:
    bond = relationship.BondState(trust=0.6, attachment=0.4, negative_ratio=0.4)
    plain = relationship.advance_bond(bond, relationship.BondEvent("chitchat", "medium", 0.0), 7200)
    repair = relationship.advance_bond(bond, relationship.BondEvent("apology", "medium", 0.0), 7200)
    assert repair.trust - plain.trust > relationship.REPAIR_TRUST_GAIN * 0.9
    assert repair.negative_ratio == pytest.approx(0.2)


def test_an_apology_without_a_quarrel_earns_no_repair_bonus() -> None:
    bond = relationship.BondState(trust=0.6, attachment=0.4, negative_ratio=0.0)
    event = relationship.BondEvent("apology", "medium", 0.0, 0.2)
    gain, _ = relationship._gains(bond, event)
    assert relationship.advance_bond(bond, event, 0.0).trust - bond.trust == pytest.approx(gain)


def test_an_apology_closes_the_hostile_episode() -> None:
    views = _replay(CLOSE, [*WARM, RUDE, RUDE, RUDE, ("apology", "high", 3 * 3600), *NEUTRAL])
    assert pick_posture(views[-2]).family is not Family.HOSTILE or (
        pick_posture(views[-2]).rung is Rung.MILD_ANNOYANCE
    )
    assert pick_posture(views[-1]).family is not Family.HOSTILE
    assert views[-1].negative_ratio < relationship.HOSTILE_RATIO


# ── Intimacy: only hostility lowers the tier under the v3 rules ───────────────


def test_intimacy_drops_under_hostility_or_strong_irritation_only() -> None:
    base = dict(trust=0.8, attachment=0.6)
    teased = _state(irritation=0.35, **base)
    furious = _state(irritation=0.55, **base)
    hostile = _state(irritation=0.3, negative_ratio=0.4, **base)
    sour = _state(mood_valence=-0.4, **base)
    assert intimacy_tier(teased) is IntimacyTier.K2
    assert intimacy_tier(furious) is IntimacyTier.K1
    assert intimacy_tier(hostile) is IntimacyTier.K1
    assert intimacy_tier(sour) is IntimacyTier.K1


def test_the_legacy_intimacy_rule_is_untouched_without_the_v3_flag() -> None:
    legacy = _state(irritation=0.35, trust=0.8, attachment=0.6).read_with(posture_rules=False)
    assert intimacy_tier(legacy) is IntimacyTier.K1
    assert intimacy_tier(replace(legacy, irritation=0.0, mood_valence=-0.1)) is IntimacyTier.K1


# ── Structure: circadian block and guilds ─────────────────────────────────────


def _directive(state: EmotionState, now: datetime = MIDNIGHT) -> str:
    return StateManager.get_unified_directive(state, state.attachment, 0.0, now)


def test_the_circadian_block_is_dropped_under_hostility_and_steady_presence() -> None:
    hostile = _state(negative_ratio=0.4, irritation=0.5, trust=0.8)
    steady = _state(sadness=0.7, trust=0.5)
    for state in (hostile, steady):
        assert "CIRCADIAN" not in _directive(state)


def test_the_circadian_block_stays_for_other_postures() -> None:
    for state in (_state(), _state(sadness=0.4, trust=0.5), _state(irritation=0.3, trust=0.6)):
        assert "[CIRCADIAN AMBIENT: Midnight Whisper]" in _directive(state)


def test_a_guild_bystander_does_not_inherit_the_rooms_irritation() -> None:
    own = _state(trust=0.8, attachment=0.5)
    blended = replace(own, irritation=0.3).read_with(speaker=own)
    assert pick_posture(blended).family is not Family.PLAYFUL
    assert pick_posture(blended).rung is not Rung.MILD_PLAYFUL_POUT
    assert intimacy_tier(blended) is IntimacyTier.K2


def test_a_guild_speaker_who_is_hostile_keeps_the_hostile_family() -> None:
    own = _state(trust=0.8, attachment=0.5, negative_ratio=0.4, irritation=0.5)
    blended = replace(own, irritation=0.6).read_with(speaker=own)
    assert pick_posture(blended).family is Family.HOSTILE


def test_the_mood_label_says_hurt_for_the_hostile_family() -> None:
    hostile = _state(negative_ratio=0.4, irritation=0.5, trust=0.8)
    teased = _state(irritation=0.5, trust=0.8, attachment=0.4)
    assert StateManager.get_mood(hostile) == "Hurt"
    assert StateManager.get_mood(replace(hostile, trust=0.3)) == "Annoyed"
    assert StateManager.get_mood(teased) == "Playful Pout"
    assert "Current Mood: Hurt" in StateManager.format_state(hostile, 0.0, 0.0, NOON)


# ── Hysteresis covers the new gates ───────────────────────────────────────────


def test_hysteresis_holds_the_family_at_the_ratio_gate() -> None:
    lone = _state(negative_ratio=0.24, irritation=0.3, trust=0.8)
    last = mood.directive_key(pick_directive(lone))
    just_over = replace(lone, negative_ratio=0.26)
    assert mood.directive_key(pick_directive(just_over)) != last
    held = mood.hold_directive(just_over, last, pick_directive)
    assert mood.directive_key(pick_directive(held)) == last
    assert abs(held.negative_ratio - just_over.negative_ratio) <= 0.02 + 1e-9


def test_hysteresis_holds_the_family_at_the_mood_gate() -> None:
    calm = _state(mood_valence=-0.28, trust=0.6)
    last = mood.directive_key(pick_directive(calm))
    soured = replace(calm, mood_valence=-0.32)
    held = mood.hold_directive(soured, last, pick_directive)
    assert mood.directive_key(pick_directive(held)) == last


# ── Flags off: byte-identical, and the approved wording is pinned ─────────────

LEGACY_DIGEST = "c282ae07fd5e4b3159ae71aad59a5a366bf47d2bdf6c9e706b722aa2b2d9d854"


def _legacy_digest() -> str:
    rng = random.Random(20261211)
    pools = {
        "irritation": (0.0, 0.1, 0.2, 0.3, 0.4, 0.55, 0.7, 0.9),
        "sadness": (0.0, 0.2, 0.4, 0.55, 0.7, 0.9),
        "trust": (0.2, 0.34, 0.4, 0.5, 0.6, 0.75, 0.9, 0.95),
        "attachment": (0.0, 0.1, 0.2, 0.45, 0.7, 0.9),
        "joy": (0.1, 0.5, 0.6),
        "shyness": (0.0, 0.3, 0.55, 0.85),
        "curiosity": (0.1, 0.6, 0.9),
        "comfort": (0.1, 0.5, 0.65, 0.9),
    }
    elapsed_hours = (0.0, 5.0, 30.0, 100.0, 1000.0)
    digest = hashlib.sha256()
    for i in range(4000):
        values = {k: rng.choice(v) for k, v in pools.items()}
        if i % 2:
            values = {k: round(rng.random(), 3) for k in pools}
        emotion = EmotionState(user_id=UUID(int=0), **values)
        hours = elapsed_hours[i % len(elapsed_hours)]
        for text in (
            StateManager.get_unified_directive(emotion, emotion.attachment, hours, NOON),
            StateManager.get_emotion_summary_caption(emotion),
            StateManager.get_mood(emotion),
            StateManager.format_state(emotion, 0.0, hours, NOON),
        ):
            digest.update(text.encode("utf-8"))
            digest.update(b"\0")
    return digest.hexdigest()


def test_flags_off_directive_caption_mood_and_state_block_are_byte_identical() -> None:
    assert _legacy_digest() == LEGACY_DIGEST


def test_the_flags_off_state_never_uses_the_v3_rules() -> None:
    state = EmotionState(user_id=uuid4(), irritation=0.5, trust=0.8, attachment=0.4)
    assert state.read.posture_rules is False
    assert legacy_rung(state) is Rung.AFFECTIONATE_POUT
    assert "Affectionate Pout" in StateManager.get_unified_directive(state, 0.4, 0.0, NOON)


def test_the_legacy_distant_displeasure_sentence_is_unchanged_and_v3_uses_the_new_one() -> None:
    legacy = EmotionState(user_id=uuid4(), irritation=0.5, trust=0.3)
    hostile = _state(irritation=0.5, trust=0.3, negative_ratio=0.4)
    assert "trước thái độ hoặc lời trêu chọc của đối phương" in _directive(legacy)
    assert "trước lời nói hoặc thái độ thiếu tôn trọng của đối phương" in _directive(hostile)
    assert "lời trêu chọc" not in _directive(hostile)


def test_the_distant_displeasure_caption_follows_the_approved_v3_wording() -> None:
    legacy = EmotionState(user_id=uuid4(), irritation=0.5, trust=0.3)
    hostile = _state(irritation=0.5, trust=0.3, negative_ratio=0.4)
    assert pick_posture(hostile).rung is Rung.DISTANT_DISPLEASURE
    assert "trêu chọc" in StateManager.get_emotion_summary_caption(legacy)
    assert StateManager.get_emotion_summary_caption(hostile) == (
        "😾 Chisa cảm thấy rất khó chịu trước lời nói hoặc thái độ thiếu tôn trọng của đối phương."
    )


def test_the_empathic_rungs_read_as_concerned_not_sad() -> None:
    assert _POSTURE_MOODS[Rung.TENDER_CONCERN] == "Concerned"
    assert _POSTURE_MOODS[Rung.STEADY_PRESENCE] == "Concerned"


APPROVED = {
    Rung.HURT_WITHDRAWAL: (
        "Chisa bị lời nói của Senpai làm tổn thương nên lặng đi và giữ khoảng cách. "
        "Hãy trả lời ngắn, điềm tĩnh, không đệm '~', không dỗi để chờ Senpai dỗ dành, "
        "và chưa đón nhận lời tán tỉnh hay đề nghị gần gũi lúc này. "
        "Em không mỉa mai, không nói lời làm đau Senpai và cũng không tự nhận lỗi thay Senpai; "
        "khi Senpai thật lòng xin lỗi, em sẵn lòng lắng nghe.",
    ),
    Rung.TENDER_CONCERN: (
        "Senpai đang buồn hoặc mệt mỏi. Chisa lắng nghe trước, hỏi han nhẹ nhàng và đón lấy "
        "cảm xúc của Senpai bằng giọng điềm tĩnh, ấm áp của em; không vội đưa ra một danh sách "
        "lời khuyên, không biến câu chuyện thành nỗi buồn của riêng em.",
    ),
    Rung.STEADY_PRESENCE: (
        "Nỗi buồn của Senpai chạm đến em. Chisa ở thật gần bên Senpai: nói chậm và dịu dàng, công "
        "nhận điều Senpai đang phải chịu, cho Senpai biết em vẫn ở đây; em vững vàng để Senpai tựa "
        "vào, không than thở và không cần Senpai quay lại an ủi em.",
    ),
}


@pytest.mark.parametrize("rung", list(APPROVED))
def test_the_approved_directive_texts_are_verbatim(rung) -> None:
    rendered = StateManager._render(Posture(Family.BASELINE, rung), True)
    assert rendered.split("\n", 1)[1] == APPROVED[rung][0]
    assert Kind(rendered.split(":", 1)[0].strip("[")) in (Kind.DEFENSE, Kind.EMOTIONAL)


def test_the_approved_captions_are_verbatim() -> None:
    assert (
        StateManager.get_emotion_summary_caption(
            _state(negative_ratio=0.4, irritation=0.5, trust=0.8)
        )
        == "🌫️ Chisa đang bị tổn thương, lặng lẽ giữ khoảng cách với Senpai."
    )
    assert (
        StateManager.get_emotion_summary_caption(_state(sadness=0.4, trust=0.5))
        == "🫖 Chisa đang lắng nghe và lo lắng cho Senpai."
    )
    assert (
        StateManager.get_emotion_summary_caption(_state(sadness=0.7, trust=0.5))
        == "🤍 Chisa đang ở bên Senpai, dịu dàng và vững vàng."
    )


def test_every_mutation_field_is_still_a_dataclass_field_of_the_entity_pair() -> None:
    state_fields = {f.name for f in fields(EmotionState)}
    assert {"reunion_absence_hours", "reunion_messages"} <= state_fields
    assert "read" in state_fields


def test_the_read_context_is_never_compared_or_shown() -> None:
    plain = EmotionState(user_id=UUID(int=1))
    read = plain.read_with(posture_rules=True, speaker=plain)
    assert read == plain
    assert "read" not in repr(read)
    assert read.read.speaker is plain and plain.read.speaker is None


def test_every_rung_has_a_posture_mood_label() -> None:
    assert set(_POSTURE_MOODS) == set(Rung)
