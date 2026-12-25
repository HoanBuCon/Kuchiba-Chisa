"""ADV-002, ADV-003, ADV-013: acquisition, theory and news wording picks lane and web search."""

from __future__ import annotations

from dataclasses import replace
from uuid import uuid4

import pytest

from app.application.chat_turns import AdvancedTurnService, TurnRequest
from app.domain.services.knowledge.cues import (
    asks_acquisition,
    asks_current,
    asks_for_theory,
    search_ready,
    theory_web_query,
)
from app.domain.services.knowledge.lane_router import Lane, choose_lane
from app.domain.services.knowledge.understanding import (
    PlanFilters,
    QuestionType,
    Understanding,
    WebNeed,
    with_current_rule,
    with_theory_rule,
)
from tests.support.fakes import turn_service


@pytest.mark.parametrize(
    "question",
    [
        "Where can I get Pecok Flower?",
        "where do I buy Goldenback Frog",
        "How do I unlock the Grand Library?",
        "Pecok Flower mua ở đâu?",
        "mua Pecok Flower o dau vay",
        "Lấy Goldenback Frog ở đâu nhỉ?",
        "kiem Pecok Flower o dau",
        "farm Goldenback Frog o dau",
        "Cách lấy Pecok Flower là gì",
        "Vị trí của The Grand Library",
    ],
)
def test_acquisition_questions_go_to_the_knowledge_lane(question: str) -> None:
    assert asks_acquisition(question)
    assert choose_lane(question, ()) is Lane.ADVANCED


@pytest.mark.parametrize(
    "question",
    [
        "Tim anh đau quá",
        "tim anh dau qua",
        "nhận ra anh từ đầu",
        "vi tri nay dep qua",
        "How do I get Chisa to like me",
        "where can I find you",
    ],
)
def test_emotional_chat_is_not_an_acquisition_question(question: str) -> None:
    assert not asks_acquisition(question)


@pytest.mark.parametrize("question", ["How are you today?", "Bạn ở đâu vậy?", "em lay gi"])
def test_small_talk_is_not_an_acquisition_question(question: str) -> None:
    assert not asks_acquisition(question)


@pytest.mark.parametrize(
    "message",
    [
        "Cộng đồng đang đoán thế nào về lý do Rover mất ký ức?",
        "cong dong dang doan gi ve Rover",
        "Mọi người suy đoán gì về Tacet Field",
        "co tin don nao ve nguon goc Lament khong",
        "Người chơi nghĩ gì về Threnodian?",
        "nguoi choi cho rang Rover la ai",
        "Is there a fan theory about the Lament?",
        "What do players speculate about Rover?",
        "headcanon about Jinhsi",
        "cong dong co gia thuyet gi ve nguon goc cua Tacet Field vay",
    ],
)
def test_guessing_wording_is_a_theory(message: str) -> None:
    assert asks_for_theory(message, has_entity=True)


@pytest.mark.parametrize(
    "message", ["Đoạn hội thoại này nói gì?", "doan hoi thoai nay noi gi", "Rover là ai?"]
)
def test_a_passage_is_not_a_guess(message: str) -> None:
    assert not asks_for_theory(message)


@pytest.mark.parametrize(
    "message",
    ["Chisa đoán xem hôm nay anh ăn gì?", "chisa doan xem anh an gi", "nghe don em co nguoi yeu"],
)
def test_guessing_games_in_chat_are_not_theory(message: str) -> None:
    assert not asks_for_theory(message)
    assert choose_lane(message, ("Chisa",)) is Lane.COMPANION


def test_a_guess_word_needs_a_lore_anchor() -> None:
    assert asks_for_theory("Mọi người đoán gì về lore Rover?")
    assert asks_for_theory("Mọi người đoán gì về Rover?", has_entity=True)
    assert not asks_for_theory("Mọi người đoán gì về Rover?")
    assert asks_for_theory("tin đồn về nhân vật mới")


def test_the_theory_rule_ignores_a_guess_without_an_anchor() -> None:
    understood = Understanding(Lane.ADVANCED, "q", question_type=QuestionType.LORE_CANON)

    assert with_theory_rule(understood, "Chisa đoán xem anh ăn gì") is understood
    assert (
        with_theory_rule(understood, "Cộng đồng đang đoán gì về Rover", ("Rover",)).question_type
        is QuestionType.LORE_THEORY
    )


def test_current_rule_keeps_canon_unless_the_llm_asked_for_the_web() -> None:
    canon = Understanding(Lane.ADVANCED, "q", question_type=QuestionType.LORE_CANON)
    asked = replace(canon, web_need=WebNeed.MAYBE)

    assert with_current_rule(canon, "banner hien tai") is canon
    assert with_current_rule(asked, "banner hien tai").question_type is QuestionType.META_CURRENT


def test_theory_rule_overrides_canon_and_searches_for_theories() -> None:
    understood = Understanding(
        Lane.ADVANCED, "Why did Rover lose memories?", question_type=QuestionType.LORE_CANON
    )

    ruled = with_theory_rule(understood, "Cộng đồng đang đoán thế nào về Rover?", ("Rover",))

    assert ruled.question_type is QuestionType.LORE_THEORY
    assert theory_web_query(ruled.query).endswith("theories")
    assert theory_web_query("Rover memory loss theory") == "Rover memory loss theory"


@pytest.mark.parametrize(
    "message",
    [
        "wuwa sap toi co su kien gi dang chu y khong",
        "Banner nhân vật hiện tại đang là của ai?",
        "What is the current banner and when does it end?",
        "Bản cập nhật mới nhất của Wuthering Waves có gì mới?",
        "Has the next Wuthering Waves version been announced yet?",
        "Hiện giờ Kuro Games có thông báo chính thức nào về game không?",
        "phien ban moi cua wuwa khi nao ra",
        "patch notes wuwa",
    ],
)
def test_current_events_wording_is_detected(message: str) -> None:
    assert asks_current(message)


@pytest.mark.parametrize(
    "message",
    [
        "Jinhsi sinh ra ở đâu?",
        "Released in version 1.0 là gì?",
        "Rover là ai",
        "Sự kiện Lament kết thúc thế nào?",
        "When does the Lament event end in the story?",
        "Sự kiện nào xảy ra tiếp theo trong Chapter II?",
    ],
)
def test_lore_is_not_current_events(message: str) -> None:
    assert not asks_current(message)


def test_current_rule_makes_news_a_required_web_search() -> None:
    understood = Understanding(Lane.ADVANCED, "", question_type=QuestionType.OUT_OF_CORPUS)

    ruled = with_current_rule(understood, "wuwa sap toi co su kien gi dang chu y khong")

    assert ruled.question_type is QuestionType.META_CURRENT
    assert ruled.web_need is WebNeed.REQUIRED
    assert "Wuthering Waves" in ruled.web_query
    assert "wuwa" not in ruled.web_query.casefold()


def test_current_rule_leaves_theory_and_personal_alone() -> None:
    theory = Understanding(Lane.ADVANCED, "q", question_type=QuestionType.LORE_THEORY)
    personal = Understanding(Lane.ADVANCED, "q", question_type=QuestionType.PERSONAL)

    assert with_current_rule(theory, "banner hien tai") is theory
    assert with_current_rule(personal, "banner hien tai") is personal


def test_search_ready_names_the_game_once() -> None:
    assert search_ready("wuwa banner") == "Wuthering Waves banner"
    assert search_ready("Wuthering Waves (wuwa) banner") == "Wuthering Waves (wuwa) banner"


class _Understander:
    def __init__(self, result: Understanding) -> None:
        self._result = result

    async def understand(self, message, previous, budget=None):
        return self._result


def _service(result: Understanding) -> AdvancedTurnService:
    return turn_service(
        None,  # type: ignore[arg-type]
        None,  # type: ignore[arg-type]
        None,  # type: ignore[arg-type]
        understander=_Understander(result),
    )


def _request(message: str) -> TurnRequest:
    return TurnRequest(owner="u", channel="web", message=message, turn_id=uuid4())


async def test_understander_cannot_send_an_acquisition_question_to_companion() -> None:
    service = _service(Understanding(Lane.COMPANION, ""))

    plan = await service._planner.plan(_request("Where can I get Pecok Flower?"), [], None)  # type: ignore[arg-type]

    assert plan.lane is Lane.ADVANCED


async def test_news_without_diacritics_plans_a_required_web_search() -> None:
    understood = Understanding(
        Lane.ADVANCED, "upcoming events", question_type=QuestionType.OUT_OF_CORPUS
    )

    plan = await _service(understood)._planner.plan(  # type: ignore[arg-type]
        _request("wuwa sap toi co su kien gi dang chu y khong"), [], None
    )

    assert plan.web_required and plan.web_query
    assert not plan.web_theory


async def test_theory_wording_plans_a_wide_web_search() -> None:
    understood = Understanding(
        Lane.ADVANCED, "Why did Rover lose his memory?", filters=PlanFilters(("Rover",))
    )

    plan = await _service(understood)._planner.plan(  # type: ignore[arg-type]
        _request("Cộng đồng đang đoán thế nào về lý do Rover mất ký ức?"), [], None
    )

    assert plan.web_theory and plan.web_required
    assert plan.web_query.endswith("theories")
