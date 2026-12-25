"""Freezes the persona wording state_manager puts into prompts and captions (CON-001)."""

import hashlib
from datetime import datetime
from uuid import UUID

from app.domain.entities.emotion import EmotionState
from app.domain.services import state_manager
from app.domain.services.state_manager import StateManager

_CIRCADIAN_HOURS = (6, 10, 12, 18, 20, 23)
_DYAD_STATES = {
    "gap_moe": {"shyness": 0.9, "attachment": 0.7},
    "confiding": {"sadness": 0.5, "trust": 0.8},
    "pout": {"irritation": 0.5, "trust": 0.7, "attachment": 0.3},
    "flustered": {"joy": 0.6, "shyness": 0.6},
    "wonder": {"comfort": 0.8, "curiosity": 0.7},
}
_TRUST_LEVELS = (0.0, 0.4, 0.6, 0.8, 0.95)
_ATTACHMENT_LEVELS = (0.0, 0.3, 0.6, 0.8, 0.95)
_AUXILIARY_LEVELS = (0.1, 0.4, 0.7, 0.9)
_ABSENCE_HOURS = (5.0, 72.0, 240.0, 1000.0)


def _emotion(**values: float) -> EmotionState:
    return EmotionState(user_id=UUID(int=0), **values)


def _table_strings() -> dict[str, str]:
    tables = (
        "_DIRECTIVE_TEXT",
        "_V3_TEXT_OVERRIDES",
        "_CAPTIONS",
        "_V3_CAPTION_OVERRIDES",
        "_POSTURE_MOODS",
    )
    return {
        f"{table}.{rung.name}": text
        for table in tables
        for rung, text in getattr(state_manager, table).items()
    }


def _ladder_strings() -> dict[str, str]:
    ladders = {
        "trust": (StateManager.get_trust_tier, _TRUST_LEVELS),
        "attachment": (StateManager.get_attachment_tier, _ATTACHMENT_LEVELS),
        "shyness": (StateManager.get_shyness_label, _AUXILIARY_LEVELS),
        "curiosity": (StateManager.get_curiosity_label, _AUXILIARY_LEVELS),
        "comfort": (StateManager.get_comfort_label, _AUXILIARY_LEVELS),
    }
    return {
        f"{name}.{level}": str(read(level))
        for name, (read, levels) in ladders.items()
        for level in levels
    }


def _rendered_strings() -> dict[str, str]:
    noon = datetime(2026, 1, 1, 12)
    strings = {
        "reunion_first": state_manager._REUNION_FIRST_MESSAGE,
        "reunion_sitting": state_manager._REUNION_SITTING,
        "circadian_block": StateManager._circadian_block(noon),
        "format_state": StateManager.format_state(_emotion(), now=noon),
    }
    for hour in _CIRCADIAN_HOURS:
        context = StateManager.get_circadian_context(datetime(2026, 1, 1, hour))
        strings[f"circadian.{hour}"] = str(context)
    for name, values in _DYAD_STATES.items():
        strings[f"dyad.{name}"] = str(StateManager.get_emotional_dyad(_emotion(**values)))
    for hours in _ABSENCE_HOURS:
        strings[f"absence.{hours}"] = StateManager.humanize_absence(hours)
    return strings


def _digests() -> dict[str, str]:
    strings = _table_strings() | _ladder_strings() | _rendered_strings()
    return {name: hashlib.sha256(text.encode()).hexdigest()[:16] for name, text in strings.items()}


def test_state_manager_wording_is_unchanged() -> None:
    assert _digests() == _FROZEN_DIGESTS


_FROZEN_DIGESTS = {
    "_DIRECTIVE_TEXT.SWEET_GAP_MOE": "98ad28f98ce0f4e9",
    "_DIRECTIVE_TEXT.VULNERABLE_CONFIDING": "1aa88237942588ab",
    "_DIRECTIVE_TEXT.AFFECTIONATE_POUT": "4d3199181ad62431",
    "_DIRECTIVE_TEXT.FLUSTERED_SWEETNESS": "763281dfb94c8356",
    "_DIRECTIVE_TEXT.RELAXED_WONDER": "3482660a49d56bc5",
    "_DIRECTIVE_TEXT.PEAK": "f1694176579f3334",
    "_DIRECTIVE_TEXT.EXTREME_FURY": "a62862cca9b23168",
    "_DIRECTIVE_TEXT.SEVERE_INDIGNATION": "5bb38de1f1a04f6f",
    "_DIRECTIVE_TEXT.POUTING_FRUSTRATION": "93fd88ea37befcfb",
    "_DIRECTIVE_TEXT.DISTANT_DISPLEASURE": "8891c15d313d560b",
    "_DIRECTIVE_TEXT.MILD_PLAYFUL_POUT": "3c92018a3c19b236",
    "_DIRECTIVE_TEXT.MILD_ANNOYANCE": "494c3b3f70a66556",
    "_DIRECTIVE_TEXT.GUARDED_SUSPICION": "74ba591e7096cb0d",
    "_DIRECTIVE_TEXT.DEEP_SORROW": "5fcab4e07d8a9471",
    "_DIRECTIVE_TEXT.PENSIVE_MELANCHOLY": "b73f23891f0a9c67",
    "_DIRECTIVE_TEXT.OVERWHELMED_TENSE": "3f14efa5aeb97c1f",
    "_DIRECTIVE_TEXT.JOYFUL_BLUSH": "afce2fbe1991fae1",
    "_DIRECTIVE_TEXT.CHEERFUL_BRIGHT": "14d35adddecf4b6c",
    "_DIRECTIVE_TEXT.SHY_BLUSH": "9013fd48dfa1ed74",
    "_DIRECTIVE_TEXT.HYPER_EXCITED": "d8301062c7a56fa5",
    "_DIRECTIVE_TEXT.CURIOUS_INTEREST": "93e0e69928533c1f",
    "_DIRECTIVE_TEXT.SANCTUARY_ZEN": "df5eec8803562775",
    "_DIRECTIVE_TEXT.COZY_WARMTH": "3d42bcec0582e525",
    "_DIRECTIVE_TEXT.CLASSIC_KUUDERE": "033a9685c4b87139",
    "_DIRECTIVE_TEXT.HURT_WITHDRAWAL": "45577796bdc2447e",
    "_DIRECTIVE_TEXT.TENDER_CONCERN": "414a628d9bcbda82",
    "_DIRECTIVE_TEXT.STEADY_PRESENCE": "ffff71dee276a136",
    "_V3_TEXT_OVERRIDES.DISTANT_DISPLEASURE": "54c813b787cab141",
    "_CAPTIONS.SWEET_GAP_MOE": "800e9b0984feebe8",
    "_CAPTIONS.VULNERABLE_CONFIDING": "eb24f36eacae2f8e",
    "_CAPTIONS.AFFECTIONATE_POUT": "3a64e51a40d5e506",
    "_CAPTIONS.FLUSTERED_SWEETNESS": "29e7cc7630b28200",
    "_CAPTIONS.RELAXED_WONDER": "7393e37d5239adbf",
    "_CAPTIONS.PEAK": "a9f50cc8ce90eb43",
    "_CAPTIONS.EXTREME_FURY": "6532a4d747914f4c",
    "_CAPTIONS.SEVERE_INDIGNATION": "6712a3a7cb325ae6",
    "_CAPTIONS.POUTING_FRUSTRATION": "ad04916af266b06c",
    "_CAPTIONS.DISTANT_DISPLEASURE": "cf647ca342b4b586",
    "_CAPTIONS.MILD_PLAYFUL_POUT": "c6f395c4f4e32a48",
    "_CAPTIONS.MILD_ANNOYANCE": "fc1f49728a6bbd73",
    "_CAPTIONS.GUARDED_SUSPICION": "6aa58b93f70b0f94",
    "_CAPTIONS.DEEP_SORROW": "9af771994f21aafe",
    "_CAPTIONS.PENSIVE_MELANCHOLY": "9e9bd18075c870cd",
    "_CAPTIONS.OVERWHELMED_TENSE": "7549fb5d16cda3a4",
    "_CAPTIONS.JOYFUL_BLUSH": "8e309b6ea02a9f96",
    "_CAPTIONS.CHEERFUL_BRIGHT": "3f948c9ff80da959",
    "_CAPTIONS.SHY_BLUSH": "89086fe4a3d2c242",
    "_CAPTIONS.HYPER_EXCITED": "2d7f6fac86520d2e",
    "_CAPTIONS.CURIOUS_INTEREST": "d7bcc245bb0f8848",
    "_CAPTIONS.SANCTUARY_ZEN": "fe5096d98f0da680",
    "_CAPTIONS.COZY_WARMTH": "e3e49ed779ea2a0c",
    "_CAPTIONS.CLASSIC_KUUDERE": "e6f90c9544f29a49",
    "_CAPTIONS.HURT_WITHDRAWAL": "89f30df6c6f7b3fa",
    "_CAPTIONS.TENDER_CONCERN": "f07a80de7517ec2c",
    "_CAPTIONS.STEADY_PRESENCE": "aa03d42708409eb1",
    "_V3_CAPTION_OVERRIDES.DISTANT_DISPLEASURE": "b724d124cd272fd3",
    "_POSTURE_MOODS.SWEET_GAP_MOE": "56fe363c670c538e",
    "_POSTURE_MOODS.VULNERABLE_CONFIDING": "3ba6f1aeede102d3",
    "_POSTURE_MOODS.AFFECTIONATE_POUT": "e0c00514119818f4",
    "_POSTURE_MOODS.FLUSTERED_SWEETNESS": "56fe363c670c538e",
    "_POSTURE_MOODS.RELAXED_WONDER": "bcbd76ed94ed60da",
    "_POSTURE_MOODS.PEAK": "725accb5a8e46d19",
    "_POSTURE_MOODS.EXTREME_FURY": "524b1a31d4552a5e",
    "_POSTURE_MOODS.SEVERE_INDIGNATION": "524b1a31d4552a5e",
    "_POSTURE_MOODS.POUTING_FRUSTRATION": "524b1a31d4552a5e",
    "_POSTURE_MOODS.DISTANT_DISPLEASURE": "524b1a31d4552a5e",
    "_POSTURE_MOODS.MILD_PLAYFUL_POUT": "e0c00514119818f4",
    "_POSTURE_MOODS.MILD_ANNOYANCE": "524b1a31d4552a5e",
    "_POSTURE_MOODS.GUARDED_SUSPICION": "38f6b83e2dc175c7",
    "_POSTURE_MOODS.DEEP_SORROW": "3ba6f1aeede102d3",
    "_POSTURE_MOODS.PENSIVE_MELANCHOLY": "3ba6f1aeede102d3",
    "_POSTURE_MOODS.OVERWHELMED_TENSE": "3ba6f1aeede102d3",
    "_POSTURE_MOODS.JOYFUL_BLUSH": "56fe363c670c538e",
    "_POSTURE_MOODS.CHEERFUL_BRIGHT": "725accb5a8e46d19",
    "_POSTURE_MOODS.SHY_BLUSH": "56fe363c670c538e",
    "_POSTURE_MOODS.HYPER_EXCITED": "bcbd76ed94ed60da",
    "_POSTURE_MOODS.CURIOUS_INTEREST": "bcbd76ed94ed60da",
    "_POSTURE_MOODS.SANCTUARY_ZEN": "38f6b83e2dc175c7",
    "_POSTURE_MOODS.COZY_WARMTH": "38f6b83e2dc175c7",
    "_POSTURE_MOODS.CLASSIC_KUUDERE": "38f6b83e2dc175c7",
    "_POSTURE_MOODS.HURT_WITHDRAWAL": "24e55158795b08b4",
    "_POSTURE_MOODS.TENDER_CONCERN": "c1f0fd9541852381",
    "_POSTURE_MOODS.STEADY_PRESENCE": "c1f0fd9541852381",
    "trust.0.0": "8808f5be94a1fa14",
    "trust.0.4": "35c03e7de3a0da74",
    "trust.0.6": "584c70ec11bd235e",
    "trust.0.8": "66cd61f32155acfc",
    "trust.0.95": "8dcd65686ab738fc",
    "attachment.0.0": "e2a6c3392c5c1da4",
    "attachment.0.3": "bc5ecfe54655ad59",
    "attachment.0.6": "c67096f1baba0c67",
    "attachment.0.8": "76362363f540a8a8",
    "attachment.0.95": "477e774d06fe1372",
    "shyness.0.1": "631edbc13fc45e9a",
    "shyness.0.4": "914166b690e60a4a",
    "shyness.0.7": "9843a29ccbfb75d4",
    "shyness.0.9": "4e5a6884d49b692d",
    "curiosity.0.1": "5e27f417dc24b2e9",
    "curiosity.0.4": "336d929238ff1025",
    "curiosity.0.7": "9718a99142762f52",
    "curiosity.0.9": "79cb60540a278a6b",
    "comfort.0.1": "fa5152577d29e1e8",
    "comfort.0.4": "7893ee76334f15aa",
    "comfort.0.7": "b4acbacfce5757b6",
    "comfort.0.9": "cccda50ae998506d",
    "reunion_first": "341b7a9db9111028",
    "reunion_sitting": "0ae1c122eba89b32",
    "circadian_block": "af86a5a7c5aaf768",
    "format_state": "95dcedb9cf0deaed",
    "circadian.6": "4891614ba4d7ccc0",
    "circadian.10": "c77f3ed26e86b8c9",
    "circadian.12": "a52d20843e10e2b6",
    "circadian.18": "4c23ec0a085f589d",
    "circadian.20": "a7387a2d97bbb48d",
    "circadian.23": "e0bad24a60297a53",
    "dyad.gap_moe": "ec7606c9ba9991de",
    "dyad.confiding": "24cf68f5f54d9f34",
    "dyad.pout": "e93bc1a5d20c0c22",
    "dyad.flustered": "cab65f5cae335e89",
    "dyad.wonder": "b49a7deab994a3f0",
    "absence.5.0": "f14ec69c76a97ca1",
    "absence.72.0": "759aa1a2da7cdd57",
    "absence.240.0": "4491a67203094978",
    "absence.1000.0": "c1d3530c75202b2a",
}
