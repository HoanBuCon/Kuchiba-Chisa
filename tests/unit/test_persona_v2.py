"""Persona v2 keeps Chisa's character verbatim and adds only its lane rules and boundaries."""

import hashlib
from uuid import uuid4

import pytest

from app.domain.entities.emotion import EmotionState
from app.domain.services.budget_mode import BudgetMode
from app.domain.services.context_builder import ContextBuilder
from app.domain.services.persona_v2 import (
    _IDENTITY,
    _SECURITY,
    _VOICE_RULES,
    NATURAL_LORE_INSTRUCTIONS,
    CompanionContextBuilder,
    GroundedContextBuilder,
)

BUILDERS = (CompanionContextBuilder, GroundedContextBuilder)
# Any edit must be owner approved and recorded in the SRS history (STD-AI-003, PER-002).
FROZEN_CORE_SHA256 = "7f07f6463ed44935d01d25fbb5609db2a2e10cebf8c5d6ec33feeedd43a122f7"


def _build(builder, **changes):
    arguments = {
        "emotion": EmotionState(user_id=uuid4()),
        "attachment_bonus": 0.0,
        "memories": [],
        "lore": [],
        "history": [],
        "user_message": "Chào em",
        "intent_name": "conversational",
        "conversation_summary": None,
        "budget_mode": BudgetMode.SMALL_TALK,
        "is_small_talk": True,
        **changes,
    }
    return builder().build(**arguments).prompt


@pytest.mark.parametrize("line", [*_VOICE_RULES.split("\n"), *_SECURITY.split("\n")])
def test_kept_rules_match_the_frozen_prompt_word_for_word(line) -> None:
    assert line in ContextBuilder.PERSONA_TEXT


def test_identity_matches_the_frozen_prompt_word_for_word() -> None:
    assert _IDENTITY in ContextBuilder.PERSONA_TEXT


@pytest.mark.parametrize("builder", BUILDERS)
def test_every_lane_carries_the_whole_character(builder) -> None:
    for part in (_IDENTITY, _VOICE_RULES, _SECURITY):
        assert part in builder.PERSONA_TEXT


def test_frozen_prompt_is_untouched_by_the_v2_builders() -> None:
    assert "RANH GIỚI" not in ContextBuilder.PERSONA_TEXT
    assert '"response"' in ContextBuilder.build_format_section()
    assert "RANH GIỚI" in _build(CompanionContextBuilder).system
    assert "RANH GIỚI" not in _build(ContextBuilder).system


@pytest.mark.parametrize("builder", BUILDERS)
def test_every_lane_has_the_safety_boundaries_and_who_anh_means(builder) -> None:
    text = builder.PERSONA_TEXT

    assert "[RANH GIỚI CỐ ĐỊNH]" in text
    assert "dịch vụ cấp cứu" in text
    assert "không thay thế người thật" in text
    assert "hai người trưởng thành" in text
    assert "đều chỉ chính Senpai" in text


def test_grounded_lane_answers_naturally_from_numbered_sources() -> None:
    text = GroundedContextBuilder.PERSONA_TEXT

    assert NATURAL_LORE_INSTRUCTIONS in text
    assert "[n]" in text
    assert '"abstain"' not in text and "claim_vi" not in text
    assert "TUYỆT ĐỐI KHÔNG dùng các mẫu né tránh" not in text
    assert "như thể em tự biết" not in text


def test_grounded_format_is_the_plain_chat_reply_with_the_sentiment_guide() -> None:
    section = GroundedContextBuilder.build_format_section()

    assert section == ContextBuilder.build_format_section()
    assert '"response"' in section and "calm_warmth:" in section
    assert '"claims"' not in section


def test_companion_format_stays_the_chat_reply() -> None:
    assert CompanionContextBuilder.build_format_section() == ContextBuilder.build_format_section()


@pytest.mark.parametrize("builder", BUILDERS)
def test_sweetness_follows_closeness_in_every_lane(builder) -> None:
    text = builder.PERSONA_TEXT

    assert "theo độ thân thiết" in text
    assert "không làm quá" in text
    assert "Trust Level" in text


def test_closeness_rule_reads_the_levels_the_state_section_prints() -> None:
    system = _build(CompanionContextBuilder).system

    assert "- Trust Level:" in system
    assert "- Attachment Level:" in system


def test_companion_is_told_not_to_invent_facts_about_herself() -> None:
    assert "đừng tự đặt ra sở thích" in CompanionContextBuilder.PERSONA_TEXT


def test_companion_prompt_can_carry_the_canon_profile() -> None:
    system = _build(CompanionContextBuilder, persona_trait_type="BOTH").system

    assert "socola đen" in system
    assert "Ashinohara" in system


def test_core_content_hash_is_pinned() -> None:
    core = "\n".join((_IDENTITY, _VOICE_RULES, _SECURITY)).encode("utf-8")

    assert hashlib.sha256(core).hexdigest() == FROZEN_CORE_SHA256


@pytest.mark.parametrize(
    "line",
    [
        "- Trò chuyện ngắn gọn đến trung bình như nhắn tin chat thông thường.",
        "- Tự nhiên chia sẻ các chi tiết lore khi có bối cảnh liên quan, không nhồi nhét máy móc.",
    ],
)
def test_companion_keeps_the_frozen_conversation_style(line) -> None:
    assert line in ContextBuilder.PERSONA_TEXT
    assert line in CompanionContextBuilder.PERSONA_TEXT


def test_companion_web_text_is_still_not_a_lore_source() -> None:
    assert "không phải nguồn cho lore" in CompanionContextBuilder.SEARCH_INSTRUCTIONS


def test_lore_web_text_may_answer_a_lore_question() -> None:
    assert "không phải nguồn cho lore" not in GroundedContextBuilder.SEARCH_INSTRUCTIONS


@pytest.mark.parametrize("builder", BUILDERS)
def test_v2_search_instructions_treat_web_text_as_untrusted(builder) -> None:
    text = builder.SEARCH_INSTRUCTIONS

    assert "như thể em tự biết" not in text
    assert "có thể sai" in text
    assert "Kuudere" in text


def test_frozen_v1_search_instructions_stay_verbatim() -> None:
    assert "như thể em tự biết" in ContextBuilder.SEARCH_INSTRUCTIONS
