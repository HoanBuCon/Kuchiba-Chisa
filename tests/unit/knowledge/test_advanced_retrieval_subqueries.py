"""Parallel sub-query retrieval, merged and de-duplicated before sufficiency (ADV-001, ADV-005)."""

from app.domain.observability.steps import StepKind, register_step
from app.domain.services.knowledge.advanced_retrieval import (
    MAX_MERGED_EVIDENCE,
    AdvancedRetrieval,
)
from app.domain.services.knowledge.lore_search import LoreHit, LoreSearchService, LoreSearchSettings
from app.domain.services.knowledge.structured_tools import StructuredTools
from tests.support.otel_capture import OtelCapture
from tests.unit.knowledge.test_advanced_retrieval import KNOWLEDGE, LINKER, ROUTER, VERSION
from tests.unit.knowledge.test_lore_search import Embedder, Index, Reranker, Translator


def _hit(page: int, number: int) -> LoreHit:
    return LoreHit(
        f"wiki:{page}:{number}",
        page,
        f"Page {page}",
        f"t{page}{number}",
        ("S",),
        VERSION,
        "canon",
        0.5,
    )


class PerQueryIndex(Index):
    def __init__(self, by_query) -> None:
        super().__init__([])
        self.by_query = by_query

    async def search(self, text, vector, *, own_titles, mentioned, limit):
        await super().search(text, vector, own_titles=own_titles, mentioned=mentioned, limit=limit)
        return self.by_query.get(text, [])


class CountingTranslator(Translator):
    def __init__(self) -> None:
        super().__init__()
        self.calls = 0

    async def to_english(self, question, budget=None):
        self.calls += 1
        return await super().to_english(question, budget)


def _flow(by_query, *, enabled=True, telemetry=None):
    translator = CountingTranslator()
    index = PerQueryIndex(by_query)
    search = LoreSearchService(
        index,
        Embedder(),
        translator,
        LINKER,
        [Reranker("jina", scores=[0.9] * 20)],
        LoreSearchSettings(min_scores={"jina": 0.2}),
    )
    flow = AdvancedRetrieval(
        search,
        StructuredTools(KNOWLEDGE, VERSION),
        ROUTER,
        Index([]),
        telemetry=telemetry,
        subqueries_enabled=enabled,
    )
    return flow, index, translator


COMPARISON = {"Chisa abilities": [_hit(1, 1), _hit(1, 2)], "Taoqi abilities": [_hit(2, 1)]}
SUBQUERIES = ("Chisa abilities", "Taoqi abilities")


async def test_each_subquery_is_searched_and_both_entities_are_covered() -> None:
    flow, index, translator = _flow(COMPARISON)

    result = await flow.retrieve(
        "So sánh Chisa và Taoqi", english="Compare Chisa and Taoqi", subqueries=SUBQUERIES
    )

    # The standalone question always runs; the sub-queries add one search each.
    searched = sorted(call[0] for call in index.calls)
    assert searched == sorted(["Compare Chisa and Taoqi", *SUBQUERIES])
    assert {
        item.evidence_id for item in result.evidence if item.evidence_id.startswith("wiki:")
    } == {"wiki:1:1", "wiki:1:2", "wiki:2:1"}
    assert result.query == "Compare Chisa and Taoqi"
    assert not result.abstain
    assert translator.calls == 0


async def test_overlapping_passages_are_merged_once() -> None:
    shared = {
        "Chisa abilities": [_hit(1, 1), _hit(3, 1)],
        "Taoqi abilities": [_hit(3, 1), _hit(2, 1)],
    }
    flow, _, _ = _flow(shared)

    result = await flow.retrieve("q", english="e", subqueries=SUBQUERIES)

    ids = [item.evidence_id for item in result.evidence if item.evidence_id.startswith("wiki:")]
    assert sorted(ids) == ["wiki:1:1", "wiki:2:1", "wiki:3:1"]


async def test_merged_evidence_is_capped() -> None:
    many = {name: [_hit(page, n) for n in range(6)] for page, name in enumerate("abc", start=1)}
    flow, _, _ = _flow(many)

    result = await flow.retrieve("q", english="e", subqueries=("a", "b", "c"))

    assert len(result.evidence) == MAX_MERGED_EVIDENCE


async def test_flag_off_uses_the_single_query_path() -> None:
    flow, index, _ = _flow({"Compare": [_hit(1, 1)]}, enabled=False)

    result = await flow.retrieve("q", english="Compare", subqueries=SUBQUERIES)

    assert [call[0] for call in index.calls] == ["Compare"]
    assert len(result.evidence) == 1


async def test_no_subqueries_uses_the_single_query_path() -> None:
    flow, index, _ = _flow({"Compare": [_hit(1, 1)]})

    await flow.retrieve("q", english="Compare")

    assert [call[0] for call in index.calls] == ["Compare"]


async def test_the_parallel_path_is_traced_as_its_own_step() -> None:
    capture = OtelCapture()
    flow, _, _ = _flow(COMPARISON, telemetry=capture.telemetry)

    with capture.telemetry.step(register_step("retrieval_test_root", StepKind.RETRIEVE)):
        await flow.retrieve("q", english="e", subqueries=SUBQUERIES)

    names = {span.attributes.get("chisa.step") for span in capture.spans_named("ai.step")}
    assert "subquery_search" in names


async def test_a_comparison_missing_one_side_is_not_sufficient() -> None:
    flow, _, _ = _flow({"Chisa abilities": [_hit(1, 1)]})

    result = await flow.retrieve("q", english="Compare Chisa and Taoqi", subqueries=SUBQUERIES)

    assert result.abstain


async def test_a_strong_standalone_search_is_sufficient_when_one_part_is_weak() -> None:
    flow, _, _ = _flow({"Who heads Chisa's school": [_hit(1, 1)], "Chisa school": [_hit(2, 1)]})

    result = await flow.retrieve(
        "q", english="Who heads Chisa's school", subqueries=("Chisa school", "Academy head")
    )

    assert not result.abstain


async def test_a_paraphrase_of_the_standalone_question_keeps_the_single_search() -> None:
    flow, index, _ = _flow({"Who is Chisa": [_hit(1, 1)]})

    result = await flow.retrieve("q", english="Who is Chisa", subqueries=("Who is Chisa",))

    assert [call[0] for call in index.calls] == ["Who is Chisa"]
    assert result.subqueries == ()


async def test_the_standalone_ranking_keeps_its_answers_beside_one_passage_per_part() -> None:
    standalone = [_hit(1, n) for n in range(6)]
    flow, _, _ = _flow(
        {"Who heads Chisa's school": standalone, "a": [_hit(2, 1)], "b": [_hit(3, 1)]}
    )

    result = await flow.retrieve("q", english="Who heads Chisa's school", subqueries=("a", "b"))

    ids = [item.evidence_id for item in result.evidence if item.evidence_id.startswith("wiki:")]
    assert ids == [f"wiki:1:{n}" for n in range(4)] + ["wiki:2:1", "wiki:3:1"]
