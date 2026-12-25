"""Question understanding with ADV_SUBQUERIES: plan fields parsed one by one (ADV-003)."""

import pytest

from app.domain.services.knowledge.lane_router import Lane
from app.domain.services.knowledge.understanding import PlanFilters, QuestionType, WebNeed
from app.infrastructure.knowledge.llm_question_understander import (
    PLAN_CACHE_PREFIX,
    SYSTEM_PROMPT,
    LlmQuestionUnderstander,
)
from tests.support.fakes import MemoryTextCache
from tests.unit.knowledge.test_llm_question_understander import FakeLlm

COMPARISON = {
    "lane": "advanced",
    "query": "Who is stronger, Chisa or Taoqi?",
    "subqueries": ["Chisa abilities", "Taoqi abilities"],
    "filters": {"entities": ["Chisa", "Taoqi"], "type": "resonator", "chapter": ""},
    "question_type": "lore_canon",
    "web_need": "maybe",
    "web_query": "Chisa Taoqi comparison",
}


async def _understand(parsed):
    llm = FakeLlm(parsed)
    result = await LlmQuestionUnderstander(llm, plan=True).understand("x", [])
    return result, llm


async def test_comparison_yields_subqueries_in_one_llm_call() -> None:
    result, llm = await _understand(COMPARISON)

    assert result.subqueries == ("Chisa abilities", "Taoqi abilities")
    assert result.filters == PlanFilters(("Chisa", "Taoqi"), "resonator", None)
    assert result.question_type is QuestionType.LORE_CANON
    assert (result.web_need, result.web_query) == (WebNeed.MAYBE, "Chisa Taoqi comparison")
    assert len(llm.prompts) == 1


async def test_plan_prompt_asks_for_the_plan_only_when_enabled() -> None:
    _, planned = await _understand(COMPARISON)
    plain = FakeLlm()
    await LlmQuestionUnderstander(plain).understand("x", [])

    assert "subqueries" in planned.prompts[0].response_schema["properties"]
    assert "subqueries" in planned.prompts[0].system
    assert plain.prompts[0].system == SYSTEM_PROMPT
    assert "subqueries" not in plain.prompts[0].response_schema["properties"]


async def test_flag_off_ignores_plan_fields() -> None:
    result = await LlmQuestionUnderstander(FakeLlm(COMPARISON)).understand("x", [])

    assert result.subqueries == ()
    assert result.filters is None
    assert result.web_need is WebNeed.NONE


@pytest.mark.parametrize(
    ("field", "bad", "attribute", "empty"),
    [
        ("subqueries", "not a list", "subqueries", ()),
        ("subqueries", [1, None, "  "], "subqueries", ()),
        ("filters", ["x"], "filters", None),
        ("filters", {"entities": "Chisa"}, "filters", None),
        ("question_type", "banana", "question_type", None),
        ("web_need", "sometimes", "web_need", WebNeed.NONE),
        ("web_query", 42, "web_query", ""),
    ],
)
async def test_a_malformed_field_is_dropped_and_the_rest_survive(
    field, bad, attribute, empty
) -> None:
    result, _ = await _understand({**COMPARISON, field: bad})

    assert getattr(result, attribute) == empty
    assert result.query == COMPARISON["query"]
    assert result.lane is Lane.ADVANCED


async def test_missing_plan_fields_leave_a_plain_understanding() -> None:
    result, _ = await _understand({"lane": "advanced", "query": "Who is Chisa?"})

    assert result.query == "Who is Chisa?"
    assert result.subqueries == ()


async def test_subqueries_are_deduplicated_and_capped_at_three() -> None:
    result, _ = await _understand({**COMPARISON, "subqueries": ["a", "a", "b", "c", "d"]})

    assert result.subqueries == ("a", "b", "c")


async def test_companion_carries_no_plan() -> None:
    result, _ = await _understand({**COMPARISON, "lane": "companion", "query": ""})

    assert result.subqueries == ()


async def test_plan_survives_the_cache_in_its_own_key_space() -> None:
    llm, cache = FakeLlm(COMPARISON), MemoryTextCache()
    understander = LlmQuestionUnderstander(llm, cache, plan=True)

    first = await understander.understand("x", [])
    second = await understander.understand("x", [])

    assert first == second
    assert len(llm.prompts) == 1
    assert all(key.startswith(PLAN_CACHE_PREFIX) for key in cache.values)


async def test_a_plain_cache_entry_is_not_read_as_a_plan() -> None:
    cache = MemoryTextCache()
    await LlmQuestionUnderstander(FakeLlm(), cache).understand("x", [])

    llm = FakeLlm(COMPARISON)
    await LlmQuestionUnderstander(llm, cache, plan=True).understand("x", [])

    assert len(llm.prompts) == 1
