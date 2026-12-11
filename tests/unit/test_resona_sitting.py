"""B4: the reunion note lasts for the sitting, not for one message (EMO-009, diagnosis Q1)."""

from __future__ import annotations

from dataclasses import replace
from uuid import UUID

import pytest

from app.domain.entities.emotion import EmotionState
from app.domain.services.emotion_engine import EmotionEngine
from app.domain.services.resona import sitting
from app.domain.services.resona.turn_update import build_mutation
from app.domain.services.state_manager import StateManager

HOUR_MS = 3_600_000
MINUTE_MS = 60_000
START_MS = 1_700_000_000_000
ENGINE = EmotionEngine()

FIRST_MARK = "[GẶP LẠI SAU"
SITTING_MARK = "[VỪA GẶP LẠI SAU"
APPROVED_SITTING_BLOCK = (
    "[VỪA GẶP LẠI SAU 3 ngày]\n"
    "Senpai mới quay lại sau một thời gian vắng và hai người đã chào nhau rồi, nên đừng chào lại "
    "hay nhắc lại chuyện vắng mặt. Nếu Senpai xin lỗi hay giải thích lý do vắng, hãy đón nhận nhẹ "
    "nhàng rồi cùng Senpai nói tiếp chuyện hiện tại; không trách, không đòi hứa hẹn, "
    "không làm Senpai thấy có lỗi.\n\n"
)


def _store(stored: EmotionState, mutation, updated_at: int) -> EmotionState:
    values = {}
    for name in ("reunion_absence_hours", "reunion_messages"):
        if getattr(mutation, name) is not None:
            values[name] = getattr(mutation, name)
    return replace(stored, updated_at=max(stored.updated_at, updated_at), **values)


class Sitting:
    """One user's message log: what the prompt would carry, then what the commit stores."""

    def __init__(self, *, attachment: float = 0.6, flags: bool = False) -> None:
        self.now = START_MS
        self.flags = flags
        self.state = EmotionState(
            user_id=UUID(int=0), attachment=attachment, updated_at=self.now
        )

    def message(self, gap_ms: int) -> str:
        """Send one message `gap_ms` after the last; returns the reunion part of its prompt."""
        self.now += gap_ms
        hours = (self.now - self.state.updated_at) / HOUR_MS
        directive = StateManager.get_unified_directive(
            self.state, self.state.attachment, hours, None
        )
        stored = replace(self.state)
        mutation = build_mutation(
            ENGINE,
            self.state,
            {"user_act": "chitchat", "strength": "low"} if self.flags else {},
            relationship_on=self.flags,
            mood_on=self.flags,
            appraisal_on=self.flags,
            message="x",
            now_ms=self.now,
        )
        self.state = _store(stored, mutation, self.state.updated_at)
        self.state = replace(self.state, updated_at=self.now)
        return directive.split("[CIRCADIAN")[0]


THREE_DAYS = 72 * HOUR_MS


@pytest.mark.parametrize("flags", [False, True], ids=["flags-off", "flags-on"])
def test_the_first_message_keeps_the_existing_block_and_the_next_four_get_the_sitting_block(
    flags,
) -> None:
    log = Sitting(flags=flags)
    first = log.message(THREE_DAYS)
    assert first.startswith(FIRST_MARK + " 3 ngày]")
    assert "Hãy mở đầu bằng niềm vui được gặp lại" in first
    for _ in range(4):
        assert log.message(MINUTE_MS) == APPROVED_SITTING_BLOCK


@pytest.mark.parametrize("flags", [False, True], ids=["flags-off", "flags-on"])
def test_the_sitting_ends_after_five_messages_with_the_reunion_as_the_first(flags) -> None:
    log = Sitting(flags=flags)
    log.message(THREE_DAYS)
    for _ in range(4):
        log.message(MINUTE_MS)
    assert log.message(MINUTE_MS) == ""
    assert log.message(MINUTE_MS) == ""


def test_the_sitting_ends_after_thirty_minutes_of_silence() -> None:
    log = Sitting()
    log.message(THREE_DAYS)
    assert log.message(29 * MINUTE_MS) == APPROVED_SITTING_BLOCK
    assert log.message(30 * MINUTE_MS) == ""
    # A silence that ended the sitting is not undone by the next quick message.
    assert log.message(MINUTE_MS) == ""


def test_a_new_reunion_after_another_long_absence_starts_a_new_sitting() -> None:
    log = Sitting()
    log.message(THREE_DAYS)
    log.message(MINUTE_MS)
    second = log.message(10 * 24 * HOUR_MS)
    assert second.startswith(FIRST_MARK + " hơn 1 tuần]")
    assert log.message(MINUTE_MS).startswith(SITTING_MARK + " hơn 1 tuần]")


def test_the_sitting_block_names_the_original_gap_not_the_current_silence() -> None:
    log = Sitting()
    log.message(40 * 24 * HOUR_MS)
    assert log.message(5 * MINUTE_MS).startswith(SITTING_MARK + " hơn 1 tháng]")


def test_the_sitting_note_needs_the_same_attachment_as_the_first_note() -> None:
    log = Sitting(attachment=0.2)
    assert log.message(THREE_DAYS) == ""
    assert log.message(MINUTE_MS) == ""


def test_a_day_without_a_long_gap_never_opens_a_sitting() -> None:
    log = Sitting()
    assert log.message(23 * HOUR_MS) == ""
    assert log.message(MINUTE_MS) == ""
    assert log.state.reunion_messages == 0


def test_the_stored_columns_follow_the_rule() -> None:
    state = EmotionState(user_id=UUID(int=0), updated_at=START_MS)
    first = sitting.reunion_fields(state, START_MS + THREE_DAYS)
    assert first == {"reunion_absence_hours": pytest.approx(72.0), "reunion_messages": 1}
    open_state = replace(state, reunion_absence_hours=72.0, reunion_messages=3)
    assert sitting.reunion_fields(open_state, START_MS + MINUTE_MS) == {
        "reunion_absence_hours": 72.0,
        "reunion_messages": 4,
    }
    full = replace(open_state, reunion_messages=sitting.SITTING_MESSAGES)
    assert sitting.reunion_fields(full, START_MS + MINUTE_MS)["reunion_messages"] == 0


def test_a_fresh_row_has_no_reunion() -> None:
    fresh = EmotionState(user_id=UUID(int=0), updated_at=0)
    assert sitting.reunion_fields(fresh, START_MS)["reunion_messages"] == 0


def test_the_pre_v3_prompt_has_the_same_first_block_text_as_before() -> None:
    state = EmotionState(user_id=UUID(int=0), attachment=0.6)
    text = StateManager.get_unified_directive(state, 0.6, 30.0, None)
    assert text.startswith(
        "[GẶP LẠI SAU 30 tiếng]\n"
        "Senpai vừa quay lại sau một thời gian vắng. Hãy mở đầu bằng niềm vui được gặp lại "
        "và một câu hỏi thăm ngắn xem dạo này Senpai thế nào, rồi trả lời nội dung chính. "
        "Em có thể nói nhẹ là em nhớ Senpai, nhưng không trách, không hờn dỗi, "
        "không làm Senpai thấy có lỗi vì đã vắng mặt.\n\n"
    )
