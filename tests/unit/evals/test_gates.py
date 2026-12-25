"""Per-category gates for web and citation behaviour, and their place in the report."""

from evals.gates import MIN_BLOCKING_SAMPLE, evaluate_gates
from evals.report import render_markdown
from evals.runner import Report
from evals.scoring import CaseResult, Status, Summary, summarize


def _result(
    case_id: str,
    category: str,
    *,
    web_ok: bool | None = None,
    citations_ok: bool | None = None,
    correct: bool = True,
) -> CaseResult:
    return CaseResult(
        case_id,
        category,
        Status.SCORED,
        correct=correct,
        web_ok=web_ok,
        citations_ok=citations_ok,
    )


def _summaries(results: list[CaseResult]) -> tuple[Summary, dict[str, Summary]]:
    categories = sorted({result.category for result in results})
    return summarize(results, set()), {
        category: summarize([r for r in results if r.category == category], set())
        for category in categories
    }


def _gates(results: list[CaseResult]):
    return evaluate_gates(*_summaries(results), results=results)


def _by_key(gates):
    return {(gate.category, gate.metric): gate for gate in gates}


def test_theory_gate_needs_web_use_and_valid_citations() -> None:
    results = [
        _result("t1", "lore_theory", web_ok=True, citations_ok=True),
        _result("t2", "lore_theory", web_ok=True, citations_ok=False),
    ]

    gates = _by_key(_gates(results))

    assert gates[("lore_theory", "web_expectation_rate")].passed is True
    assert gates[("lore_theory", "citation_validity")].passed is False
    assert ("lore_theory", "hedge_rate") not in gates


def test_canon_control_gate_catches_a_leak() -> None:
    results = [_result(f"c{n}", "canon_control", web_ok=n != 0) for n in range(10)]

    gate = _by_key(_gates(results))[("canon_control", "web_expectation_rate")]

    assert gate.value == 0.9 and gate.passed is False


def test_a_gate_without_data_fails() -> None:
    gates = _by_key(_gates([_result("m1", "meta")]))

    assert gates[("meta", "web_expectation_rate")].passed is False
    assert gates[("overall", "citation_validity")].passed is False


def test_small_groups_are_report_only() -> None:
    gates = _gates([_result("m1", "meta", web_ok=True)])

    assert not any(gate.blocking for gate in gates)
    assert MIN_BLOCKING_SAMPLE == 50


def test_group_reaching_the_minimum_sample_blocks() -> None:
    results = [_result(f"m{n}", "meta", web_ok=True) for n in range(MIN_BLOCKING_SAMPLE)]

    gate = _by_key(_gates(results))[("meta", "web_expectation_rate")]

    assert gate.blocking and gate.passed is True


def test_errors_count_as_misses_in_the_accuracy_that_includes_them() -> None:
    results = [
        _result("a", "lore_single_hop"),
        _result("b", "lore_single_hop"),
        CaseResult("c", "lore_single_hop", Status.ERROR),
        CaseResult("d", "lore_single_hop", Status.ERROR),
    ]

    summary = summarize(results, set())

    assert summary.accuracy == 1.0
    assert summary.accuracy_with_errors == 0.5


def test_categories_absent_from_the_run_fail_their_gates_without_blocking() -> None:
    gates = _gates([_result("l1", "lore_single_hop")])

    absent = [gate for gate in gates if gate.category != "overall"]
    assert absent and not any(gate.passed or gate.blocking for gate in absent)


def test_report_lists_gates_and_the_new_columns() -> None:
    results = [_result("t1", "lore_theory", web_ok=False, citations_ok=True)]
    overall, by_category = _summaries(results)
    report = Report(
        evaluator_version="e",
        dataset_version="d",
        dataset_approval="a",
        source_snapshot="s",
        target="t",
        generated_at="now",
        overall=overall,
        by_category=by_category,
        by_split={},
        unverified_cases=[],
        manual_review=[],
        cases=results,
        gates=evaluate_gates(overall, by_category, results=results),
    )

    markdown = render_markdown(report)

    assert "Web as expected" in markdown
    row = "| lore_theory | web_expectation_rate | ≥ 0.90 | 0.00 | FAIL | report only (n=1) |"
    assert row in markdown
