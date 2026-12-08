"""Two-tier corrective retrieval: four branches, bounded Refine, no LLM in tier 1 (ADV-007)."""

from types import SimpleNamespace

import pytest

from app.domain.interfaces.llm_provider import LLMCallBudget, LLMError
from app.domain.services.knowledge.advanced_retrieval import AdvancedRetrieval
from app.domain.services.knowledge.lore_search import LoreHit, LoreSearchService, LoreSearchSettings
from app.domain.services.knowledge.refine import (
    SNIPPET_CHARS,
    RefineAction,
    RefineDecision,
    RefineError,
)
from app.domain.services.knowledge.structured_tools import StructuredTools
from app.domain.services.knowledge.turn_budget import new_advanced_budget
from app.domain.services.knowledge.understanding import (
    Lane,
    PlanFilters,
    QuestionType,
    Understanding,
)
from app.infrastructure.knowledge.llm_refiner import LlmRefiner, refine_prompt
from tests.support.otel_capture import OtelCapture
from tests.unit.knowledge.test_advanced_retrieval import KNOWLEDGE, LINKER, ROUTER, VERSION
from tests.unit.knowledge.test_lore_search import Embedder, Index, Reranker, Translator

LONG_TEXT = "SECRET-BODY " + "x" * 600


def _hit(number: int, kind="canon", title="Chisa", text=None) -> LoreHit:
    return LoreHit(
        f"wiki:1:{number}", 1, title, text or f"text {number}", ("S",), VERSION, kind, 0.5
    )


class ScriptedIndex(Index):
    """Answers by query text and by whether the search was relaxed (no entity channels)."""

    def __init__(self, by_query, relaxed_hits=()) -> None:
        super().__init__([])
        self.by_query, self.relaxed_hits = by_query, list(relaxed_hits)

    async def search(self, text, vector, *, own_titles, mentioned, limit):
        await super().search(text, vector, own_titles=own_titles, mentioned=mentioned, limit=limit)
        if not mentioned and text in self.by_query and not self.relaxed_hits:
            return self.by_query[text]
        if not mentioned:
            return self.relaxed_hits
        return self.by_query.get(text, [])


class FakeRefiner:
    def __init__(self, decision=None, error=None) -> None:
        self.decision = decision or RefineDecision(RefineAction.ABSTAIN)
        self.error = error
        self.requests = []

    async def refine(self, request, budget=None):
        self.requests.append(request)
        if self.error:
            raise self.error
        return self.decision


class WeakThenStrongReranker(Reranker):
    """Scores a search by its query: the rewritten one is strong, the rest are weak."""

    def __init__(self, strong_queries) -> None:
        super().__init__("jina")
        self.strong_queries = strong_queries

    async def rerank(self, query, documents):
        score = 0.9 if query in self.strong_queries else 0.05
        return [score] * len(documents)


def _flow(index, dialogue=(), *, strong=(), refiner=None, enabled=True, telemetry=None):
    search = LoreSearchService(
        index,
        Embedder(),
        Translator("What is Chisa's blood type?"),
        LINKER,
        [WeakThenStrongReranker(strong)],
        LoreSearchSettings(min_scores={"jina": 0.2}),
    )
    dialogue_index = Index(list(dialogue))
    flow = AdvancedRetrieval(
        search,
        StructuredTools(KNOWLEDGE, VERSION),
        ROUTER,
        dialogue_index,
        telemetry=telemetry,
        corrective_enabled=enabled,
        refiner=refiner,
        web_available=True,
    )
    return flow, dialogue_index


def _turn_budget() -> LLMCallBudget:
    """An Advanced turn after the understanding call."""
    budget = new_advanced_budget(30.0)
    budget.used_calls = 1
    return budget


PLAN = Understanding(Lane.ADVANCED, "q", question_type=QuestionType.LORE_CANON)
BLOOD = "What is Chisa's blood type?"


async def test_sufficient_evidence_runs_no_correction() -> None:
    index = ScriptedIndex({BLOOD: [_hit(1)]})
    flow, dialogue = _flow(index, strong=(BLOOD,))

    result = await flow.retrieve("Nhóm máu của Chisa?", _turn_budget(), plan=PLAN)

    assert not result.abstain and not result.expanded
    assert len(index.calls) == 1 and dialogue.calls == []


async def test_partial_widens_once_and_answers_from_scoped_dialogue() -> None:
    index = ScriptedIndex({BLOOD: [_hit(1)]})
    refiner = FakeRefiner()
    flow, dialogue = _flow(index, [_hit(9, "dialogue")], refiner=refiner)

    result = await flow.retrieve("Nhóm máu của Chisa?", _turn_budget(), plan=PLAN)

    assert result.expanded and not result.abstain
    assert len(dialogue.calls) == 1 and dialogue.calls[0][2] == ("Chisa",)
    # Refine may still need the second retrieval round, so no relaxed search runs (ADV-009).
    assert len(index.calls) == 1
    assert refiner.requests == []


async def test_without_refine_the_widening_runs_a_relaxed_search() -> None:
    index = ScriptedIndex({BLOOD: [_hit(1)]})
    flow, _ = _flow(index, [_hit(9, "dialogue")])

    await flow.retrieve("Nhóm máu của Chisa?", _turn_budget(), plan=PLAN)

    # The widening search drops the entity channels.
    assert len(index.calls) == 2 and index.calls[-1][1:3] == ((), ())


async def test_severe_shortfall_refines_and_retrieves_one_more_round() -> None:
    index = ScriptedIndex({BLOOD: [_hit(1)], "Chisa blood group": [_hit(2)]})
    refiner = FakeRefiner(RefineDecision(RefineAction.REWRITE, "Chisa blood group"))
    flow, _ = _flow(index, strong=("Chisa blood group",), refiner=refiner)

    result = await flow.retrieve("Nhóm máu của Chisa?", _turn_budget(), plan=PLAN)

    assert not result.abstain
    assert len(refiner.requests) == 1
    assert [call[0] for call in index.calls].count("Chisa blood group") == 1
    assert any(item.evidence_id == "wiki:1:2" for item in result.evidence)


async def test_still_weak_after_refine_abstains() -> None:
    index = ScriptedIndex({BLOOD: [_hit(1)], "again": [_hit(2)]})
    refiner = FakeRefiner(RefineDecision(RefineAction.REWRITE, "again"))
    flow, _ = _flow(index, refiner=refiner)

    assert (await flow.retrieve("Nhóm máu của Chisa?", _turn_budget(), plan=PLAN)).abstain


async def test_refine_abstain_decision_abstains_without_another_search() -> None:
    index = ScriptedIndex({BLOOD: [_hit(1)]})
    flow, _ = _flow(index, refiner=FakeRefiner())

    result = await flow.retrieve("Nhóm máu của Chisa?", _turn_budget(), plan=PLAN)

    assert result.abstain
    assert [call[0] for call in index.calls] == [BLOOD]


async def test_tier_one_makes_no_llm_call() -> None:
    index = ScriptedIndex({BLOOD: [_hit(1)]})
    refiner = FakeRefiner()
    flow, _ = _flow(index, [_hit(9, "dialogue")], refiner=refiner)
    budget = LLMCallBudget(max_calls=3)

    await flow.retrieve("Nhóm máu của Chisa?", budget, plan=PLAN)

    assert budget.used_calls == 0 and refiner.requests == []


async def test_refine_input_has_no_full_evidence_text() -> None:
    index = ScriptedIndex({BLOOD: [_hit(1, text=LONG_TEXT)]})
    refiner = FakeRefiner()
    flow, _ = _flow(index, refiner=refiner)

    await flow.retrieve("Nhóm máu của Chisa?", _turn_budget(), plan=PLAN)

    hits = refiner.requests[0].hits
    assert hits and all(len(hit.snippet) <= SNIPPET_CHARS for hit in hits)
    prompt = refine_prompt(refiner.requests[0])
    assert LONG_TEXT not in prompt.user_message
    assert "x" * (SNIPPET_CHARS + 1) not in prompt.user_message


async def test_refine_is_skipped_when_no_call_is_left_for_the_composer() -> None:
    index = ScriptedIndex({BLOOD: [_hit(1)]})
    refiner = FakeRefiner(RefineDecision(RefineAction.REWRITE, "again"))
    flow, _ = _flow(index, refiner=refiner)
    budget = _turn_budget()
    budget.used_calls = 2

    result = await flow.retrieve("Nhóm máu của Chisa?", budget, plan=PLAN)

    assert result.abstain and refiner.requests == []
    assert "refine_skipped_budget" in result.degraded


async def test_refine_failure_abstains_with_a_reason() -> None:
    index = ScriptedIndex({BLOOD: [_hit(1)]})
    flow, _ = _flow(index, refiner=FakeRefiner(error=RefineError("x")))

    result = await flow.retrieve("Nhóm máu của Chisa?", _turn_budget(), plan=PLAN)

    assert result.abstain and "refine_failed" in result.degraded


@pytest.mark.parametrize(
    ("question_type", "web_query"),
    [
        (QuestionType.LORE_CANON, "chisa banner"),
        (QuestionType.LORE_THEORY, "chisa banner"),
        (None, "chisa banner"),
        (QuestionType.META_CURRENT, "chisa banner"),
        (QuestionType.PERSONAL, ""),
    ],
)
async def test_web_decision_is_allowed_unless_personal(question_type, web_query) -> None:
    index = ScriptedIndex({BLOOD: [_hit(1)]})
    refiner = FakeRefiner(RefineDecision(RefineAction.WEB, "chisa banner"))
    flow, _ = _flow(index, refiner=refiner)
    plan = Understanding(Lane.ADVANCED, "q", question_type=question_type)

    result = await flow.retrieve("Nhóm máu của Chisa?", _turn_budget(), plan=plan)

    assert result.abstain and result.web_query == web_query


async def test_missing_planned_entity_widens_even_when_search_is_strong() -> None:
    index = ScriptedIndex({BLOOD: [_hit(1)]})
    flow, dialogue = _flow(index, strong=(BLOOD,))
    plan = Understanding(
        Lane.ADVANCED, "q", filters=PlanFilters(entities=("Lynae",)), question_type=None
    )

    result = await flow.retrieve("Nhóm máu của Chisa và Lynae?", _turn_budget(), plan=plan)

    assert result.expanded and not result.abstain
    assert any(
        item.evidence_id.startswith("kb:") and ":3" in item.evidence_id for item in result.evidence
    )


async def test_flag_off_keeps_the_legacy_dialogue_fallback() -> None:
    index = ScriptedIndex({BLOOD: [_hit(1)]})
    flow, dialogue = _flow(index, [_hit(9, "dialogue")], enabled=False, refiner=FakeRefiner())

    result = await flow.retrieve("Nhóm máu của Chisa?", _turn_budget())

    assert result.expanded and not result.abstain
    assert len(index.calls) == 1 and len(dialogue.calls) == 1


async def test_corrective_and_refine_are_traced_as_steps() -> None:
    capture = OtelCapture()
    index = ScriptedIndex({BLOOD: [_hit(1)]})
    flow, _ = _flow(index, refiner=FakeRefiner(), telemetry=capture.telemetry)

    await flow.retrieve("Nhóm máu của Chisa?", _turn_budget(), plan=PLAN)

    names = {span.attributes.get("chisa.step") for span in capture.spans_named("ai.step")}
    assert {"corrective", "refine"} <= names


class FakeLlm:
    def __init__(self, parsed=None, error=None) -> None:
        self.parsed, self.error, self.prompts = parsed, error, []

    async def generate(self, prompt):
        self.prompts.append(prompt)
        if self.error:
            raise self.error
        return SimpleNamespace(parsed=self.parsed)


async def test_llm_refiner_parses_the_decision() -> None:
    llm = FakeLlm({"action": "rewrite", "query": " Chisa blood group "})
    request = SimpleNamespace(
        query="q", subqueries=(), entities=(), question_type=None, web_allowed=False, hits=()
    )

    decision = await LlmRefiner(llm).refine(request)

    assert decision == RefineDecision(RefineAction.REWRITE, "Chisa blood group")
    assert llm.prompts[0].output_contract_name == "corrective_refine"


@pytest.mark.parametrize("failure", [{"action": "explode"}, LLMError("down")])
async def test_llm_refiner_failures_raise_refine_error(failure) -> None:
    llm = FakeLlm(failure) if isinstance(failure, dict) else FakeLlm(error=failure)
    request = SimpleNamespace(
        query="q", subqueries=(), entities=(), question_type=None, web_allowed=False, hits=()
    )

    with pytest.raises(RefineError):
        await LlmRefiner(llm).refine(request)


async def test_an_agentic_tool_call_without_a_budget_never_refines() -> None:
    index = ScriptedIndex({BLOOD: [_hit(1)]})
    refiner = FakeRefiner(RefineDecision(RefineAction.REWRITE, "Chisa blood group"))
    flow, _ = _flow(index, refiner=refiner)

    result = await flow.retrieve("Nhóm máu của Chisa?", plan=PLAN)

    assert refiner.requests == []
    assert result.abstain
    # With no Refine round to save for, the widening runs its relaxed search.
    assert len(index.calls) == 2


async def test_a_skipped_refine_does_not_mark_the_turn_extended() -> None:
    index = ScriptedIndex({BLOOD: [_hit(1)]})
    flow, _ = _flow(index, refiner=FakeRefiner())
    budget = _turn_budget()
    budget.used_calls = 2

    await flow.retrieve("Nhóm máu của Chisa?", budget, plan=PLAN)

    assert not budget.extended
