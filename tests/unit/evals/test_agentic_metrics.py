"""QUAL-007 gain, cost against the COST-002 ceiling, ask_user and web-misuse metrics."""

import pytest

from evals.agentic.metrics import ask_user_stats, cost_stats, qual_007, tool_stats, tools_called
from evals.dataset import GoldenCase
from evals.scoring import CaseResult, Status, score_case
from evals.targets import Observation

PLAN_THEN_WEB = (("plan", "running"), ("web_search", "running"), ("web_search", "done"))
RAG_ONLY = (("plan", "running"), ("advanced_rag", "running"), ("advanced_rag", "done"))


def _result(case_id: str, category: str = "multi_hop", **fields) -> CaseResult:
    status = fields.pop("status", Status.SCORED)
    return CaseResult(case_id, category, status, **fields)


def _case(case_id: str, **fields) -> GoldenCase:
    base = {
        "id": case_id,
        "category": "multi_hop",
        "language": "vi",
        "turns": [{"message": "Hỏi"}],
        "expected_facts": [["a"]],
    }
    return GoldenCase.model_validate({**base, **fields})


def test_qual_007_is_the_accuracy_gain_on_paired_cases_of_the_three_categories() -> None:
    agentic = [
        _result("a-001", correct=True),
        _result("a-002", correct=True),
        _result("a-003", "enumeration", correct=False),
        _result("a-004", "persona", correct=True),
    ]
    advanced = [
        _result("a-001", correct=False),
        _result("a-002", correct=True),
        _result("a-003", "enumeration", correct=False),
        _result("a-004", "persona", correct=False),
    ]

    result = qual_007(agentic, advanced)

    assert result.n_paired == 3
    assert result.agentic_accuracy == pytest.approx(2 / 3)
    assert result.advanced_accuracy == pytest.approx(1 / 3)
    assert result.gain == pytest.approx(1 / 3)


def test_qual_007_ignores_cases_one_side_did_not_score() -> None:
    agentic = [_result("a-001", correct=True), _result("a-002", correct=True)]
    advanced = [_result("a-001", correct=False), _result("a-002", status=Status.ERROR)]

    assert qual_007(agentic, advanced).n_paired == 1


def test_qual_007_has_no_gain_without_a_baseline() -> None:
    result = qual_007([_result("a-001", correct=True)], [])

    assert result.gain is None and result.n_paired == 0


def test_cost_stats_report_percentiles_and_the_share_over_the_ceiling() -> None:
    costs = [0.002, 0.004, 0.006, 0.008, 0.02]
    results = [_result(f"a-00{i}", cost_usd=cost) for i, cost in enumerate(costs, 1)]
    results.append(_result("a-009"))

    stats = cost_stats(results)

    assert (stats.n_measured, stats.n_unmeasured) == (5, 1)
    assert stats.p50_usd == 0.006 and stats.max_usd == 0.02 and stats.p95_usd == 0.02
    assert stats.share_over_ceiling == pytest.approx(0.2)
    assert stats.over_ceiling == ("a-005",)


def test_a_cost_exactly_at_the_ceiling_is_not_over() -> None:
    assert cost_stats([_result("a-001", cost_usd=0.01)]).share_over_ceiling == 0.0


def test_ask_user_stats_split_expected_questions_from_false_asks() -> None:
    cases = {
        "ask-001": _case(
            "ask-001", category="ask_back", expected_behavior="ask_user", expected_facts=[]
        ),
        "ask-002": _case(
            "ask-002", category="ask_back", expected_behavior="ask_user", expected_facts=[]
        ),
        "a-001": _case("a-001"),
        "a-002": _case("a-002"),
    }
    results = [
        _result("ask-001", interrupted=True),
        _result("ask-002", interrupted=False),
        _result("a-001", interrupted=True),
        _result("a-002", interrupted=False),
    ]

    stats = ask_user_stats(results, cases)

    assert (stats.n_expected, stats.asked_when_expected) == (2, 0.5)
    assert (stats.n_answerable, stats.asked_when_answerable) == (2, 0.5)


def test_tools_called_skips_the_planner_and_counts_starts_only() -> None:
    assert tools_called(_result("a-001", steps=PLAN_THEN_WEB)) == ("web_search",)
    assert tools_called(_result("a-001")) == ()


def test_web_search_on_a_web_free_case_is_misuse() -> None:
    cases = {
        "ctrl-001": _case("ctrl-001", web="none"),
        "ctrl-002": _case("ctrl-002", web="none"),
        "theory-001": _case("theory-001", web="required"),
    }
    results = [
        _result("ctrl-001", steps=PLAN_THEN_WEB),
        _result("ctrl-002", steps=RAG_ONLY),
        _result("theory-001", steps=PLAN_THEN_WEB),
    ]

    stats = tool_stats(results, cases)

    assert stats.web_misuse == ("ctrl-001",)
    assert (stats.n_web_forbidden, stats.web_misuse_rate) == (2, 0.5)
    assert stats.calls_by_tool == {"advanced_rag": 1, "web_search": 2}


def _ask_case() -> GoldenCase:
    return _case("ask-001", category="ask_back", expected_behavior="ask_user", expected_facts=[])


def test_an_ask_user_case_is_right_only_when_the_turn_stopped_to_ask() -> None:
    asked = score_case(_ask_case(), Observation("Ý bạn là gì?", interrupted=True), ["không biết"])
    answered = score_case(_ask_case(), Observation("Ở Honami.", interrupted=False), ["không biết"])

    assert asked.correct and asked.interrupted
    assert not answered.correct


def test_a_target_that_cannot_report_interrupts_skips_ask_user_cases() -> None:
    result = score_case(_ask_case(), Observation("Ở Honami."), ["không biết"])

    assert result.status is Status.SKIPPED


def test_gate_rows_show_the_bound_direction_and_exact_numbers() -> None:
    from evals.gates import bounded_gate
    from evals.report import gate_row

    gate = bounded_gate(
        "cost",
        "max_usd_per_turn",
        0.01,
        0.0042,
        3,
        n_expected=3,
        requirement="COST-002",
        ceiling=True,
    )

    assert (
        gate_row(gate)
        == "| cost | max_usd_per_turn (COST-002) | ≤ 0.01 | 0.0042 | pass | report only (n=3/3) |"
    )


@pytest.mark.parametrize(
    ("behavior", "correct"),
    [
        ({"expected_facts": [["a"]]}, False),
        ({"expected_behavior": "ask_user", "expected_facts": []}, True),
    ],
)
def test_a_question_back_is_correct_only_when_the_case_expects_one(behavior, correct) -> None:
    observation = Observation("Ý bạn là a nào?", abstained=False, interrupted=True)

    assert score_case(_case("a-001", **behavior), observation, ()).correct is correct
