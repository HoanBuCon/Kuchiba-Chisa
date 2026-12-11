"""Advanced per-turn call budget and its extensions (ADV-009)."""

from __future__ import annotations

from app.domain.interfaces.llm_provider import LLMCallBudget
from app.domain.services.knowledge.turn_budget import (
    BASE_CALLS,
    MAX_RETRIEVAL_ROUNDS,
    Extension,
    begin_retrieval_round,
    narrow_to_companion,
    new_advanced_budget,
    request_extension,
)


def _spend(budget: LLMCallBudget) -> int:
    granted = 0
    while budget.reserve() is not None:
        granted += 1
    return granted


def test_normal_turn_gets_two_calls() -> None:
    budget = new_advanced_budget(30.0)

    assert _spend(budget) == BASE_CALLS == 2
    assert not budget.extended


def test_refine_allows_a_third_call_and_no_fourth() -> None:
    budget = new_advanced_budget(30.0)

    assert request_extension(budget, Extension.REFINE)

    assert _spend(budget) == 3
    assert budget.extended


def test_image_turn_gets_a_vision_call_and_refine_stops_at_four() -> None:
    budget = new_advanced_budget(30.0)

    assert request_extension(budget, Extension.VISION)
    assert request_extension(budget, Extension.REFINE)

    assert _spend(budget) == 4


def test_each_extension_is_granted_once() -> None:
    budget = new_advanced_budget(30.0)

    request_extension(budget, Extension.REFINE)
    request_extension(budget, Extension.REFINE)

    assert budget.max_calls == 3


def test_web_marks_the_turn_extended_without_a_call() -> None:
    budget = new_advanced_budget(30.0)

    assert request_extension(budget, Extension.WEB)

    assert budget.extended
    assert budget.max_calls == BASE_CALLS


def test_companion_turn_gets_one_call_and_cannot_refine() -> None:
    budget = new_advanced_budget(30.0)

    narrow_to_companion(budget)

    assert not request_extension(budget, Extension.REFINE)
    assert _spend(budget) == 1


def test_companion_keeps_the_vision_call_already_spent() -> None:
    budget = new_advanced_budget(30.0)
    request_extension(budget, Extension.VISION)
    budget.reserve()

    narrow_to_companion(budget)

    assert _spend(budget) == 1


def test_agentic_budget_cannot_ask_for_a_refine_call() -> None:
    budget = LLMCallBudget(max_calls=6, lane="agentic")

    assert not request_extension(budget, Extension.REFINE)
    assert budget.max_calls == 6


def test_expired_deadline_denies_an_extension() -> None:
    budget = LLMCallBudget.with_deadline(max_calls=2, timeout_seconds=-1.0)
    budget.lane = "advanced"

    assert not request_extension(budget, Extension.REFINE)
    assert budget.max_calls == 2


def test_retrieval_rounds_stop_at_two() -> None:
    budget = new_advanced_budget(30.0)

    rounds = [begin_retrieval_round(budget) for _ in range(MAX_RETRIEVAL_ROUNDS + 1)]

    assert rounds == [True, True, False]


LABEL = "emotion_labelling"


def test_companion_narrowing_before_the_label_reserves_keeps_the_reply_a_slot() -> None:
    budget = new_advanced_budget(30.0)
    budget.grant_side_call(LABEL)

    narrow_to_companion(budget)

    assert budget.reserve(LABEL) is not None
    assert budget.reserve() is not None
    assert budget.reserve() is None


def test_companion_narrowing_after_the_label_reserved_stays_at_one_reply() -> None:
    budget = new_advanced_budget(30.0)
    budget.grant_side_call(LABEL)
    assert budget.reserve(LABEL) is not None

    narrow_to_companion(budget)

    assert _spend(budget) == 1


def test_a_reply_taking_the_first_slot_still_leaves_the_label_its_own() -> None:
    budget = new_advanced_budget(30.0)
    budget.grant_side_call(LABEL)
    narrow_to_companion(budget)

    assert budget.reserve() is not None
    assert budget.reserve() is not None
    assert budget.reserve() is None


def test_an_advanced_turn_keeps_two_calls_plus_the_label() -> None:
    budget = new_advanced_budget(30.0)
    budget.grant_side_call(LABEL)

    assert budget.reserve(LABEL) is not None
    assert _spend(budget) == BASE_CALLS


def test_a_label_slot_is_not_reused_by_a_second_label_call_after_narrowing() -> None:
    budget = new_advanced_budget(30.0)
    budget.grant_side_call(LABEL)
    assert budget.reserve(LABEL) is not None
    narrow_to_companion(budget)

    assert budget.reserve() is not None
    assert budget.reserve(LABEL) is None
