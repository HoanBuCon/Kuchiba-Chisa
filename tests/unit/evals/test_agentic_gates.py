"""Agentic gate verdicts cite their requirement and never block on a small sample."""

import pytest

from evals.agentic.metrics import (
    AgenticMetrics,
    AskUserStats,
    CostStats,
    Coverage,
    Grounding,
    Qual007,
    ToolStats,
)
from evals.gates import MIN_BLOCKING_SAMPLE, evaluate_agentic_gates


def _metrics(**overrides) -> AgenticMetrics:
    parts = {
        "n_cases": 60,
        "n_scored": 60,
        "coverage": Coverage(cases=60, qual_007=60, ask_user=10, web_forbidden=20),
        "n_latencies": 60,
        "qual_007": Qual007(60, 0.8, 0.6, 0.2, (0.6, 0.9)),
        "cost": CostStats(60, 0, 0.005, 0.004, 0.008, 0.009, 0.0, ()),
        "ask_user": AskUserStats(10, 0.9, 40, 0.05),
        "tools": ToolStats({"advanced_rag": 60}, 1.0, 20, 0.0, ()),
        "latency_p95_ms": 20_000.0,
    }
    return AgenticMetrics(**{**parts, **overrides})


def _by_requirement(metrics: AgenticMetrics):
    return {gate.requirement.split(",")[0]: gate for gate in evaluate_agentic_gates(metrics)}


def test_healthy_run_passes_every_gate_and_blocks_with_a_large_sample() -> None:
    gates = _by_requirement(_metrics())

    assert {"QUAL-007", "COST-002", "PERF-006", "AGT-008", "ADR-0009"} <= set(gates)
    assert all(gate.passed for gate in gates.values())
    assert gates["QUAL-007"].blocking and gates["QUAL-007"].n_scored >= MIN_BLOCKING_SAMPLE


def test_gain_below_fifteen_points_fails_qual_007() -> None:
    gates = _by_requirement(_metrics(qual_007=Qual007(60, 0.7, 0.6, 0.1, (0.5, 0.8))))

    assert gates["QUAL-007"].passed is False


def test_exactly_fifteen_points_passes_qual_007() -> None:
    gates = _by_requirement(_metrics(qual_007=Qual007(60, 0.75, 0.60, 0.15, (0.5, 0.8))))

    assert gates["QUAL-007"].passed is True


def test_one_turn_over_the_cost_ceiling_fails_cost_002() -> None:
    cost = CostStats(60, 0, 0.005, 0.004, 0.008, 0.0101, 1 / 60, ("a-001",))

    assert _by_requirement(_metrics(cost=cost))["COST-002"].passed is False


def test_an_unpriced_turn_fails_cost_002() -> None:
    cost = CostStats(59, 1, 0.005, 0.004, 0.008, 0.009, 0.0, ())

    assert _by_requirement(_metrics(cost=cost))["COST-002"].passed is False


def test_a_run_with_no_case_fails_every_gate() -> None:
    empty = _metrics(
        n_cases=0,
        n_scored=0,
        coverage=Coverage(0, 0, 0, 0),
        qual_007=Qual007(0, None, None, None, (0.0, 0.0)),
        cost=CostStats(0, 0, None, None, None, None, None, ()),
        ask_user=AskUserStats(0, None, 0, None),
        tools=ToolStats({}, None, 0, None, ()),
        n_latencies=0,
        latency_p95_ms=None,
        grounding=Grounding(0, None, None, 0, 0),
    )

    assert [gate.passed for gate in evaluate_agentic_gates(empty)] == [False] * 7


def test_good_values_over_part_of_the_cases_fail_and_stay_blocking() -> None:
    gates = _by_requirement(
        _metrics(
            n_scored=2,
            n_latencies=2,
            qual_007=Qual007(2, 1.0, 0.0, 1.0, (0.3, 1.0)),
            cost=CostStats(2, 0, 0.005, 0.004, 0.008, 0.009, 0.0, ()),
            ask_user=AskUserStats(1, 1.0, 1, 0.0),
            tools=ToolStats({}, 0.0, 1, 0.0, ()),
        )
    )

    assert not any(gate.passed for gate in gates.values())
    assert gates["QUAL-007"].blocking and gates["COST-002"].blocking


def test_answers_left_unjudged_fail_the_judge_gates() -> None:
    gates = _by_requirement(_metrics(grounding=Grounding(3, 1.0, 1.0, 0, 40)))

    assert gates["QUAL-001"].passed is False and gates["QUAL-002"].passed is False


def test_slow_p95_fails_perf_006() -> None:
    assert _by_requirement(_metrics(latency_p95_ms=30_001.0))["PERF-006"].passed is False


def test_web_misuse_above_five_percent_fails() -> None:
    tools = ToolStats({"web_search": 3}, 1.0, 20, 0.1, ("a-001", "a-002"))

    assert _by_requirement(_metrics(tools=tools))["ADR-0009"].passed is False


def test_small_samples_report_but_never_block() -> None:
    gates = _by_requirement(
        _metrics(
            coverage=Coverage(cases=28, qual_007=16, ask_user=4, web_forbidden=5),
            qual_007=Qual007(16, 0.9, 0.5, 0.4, (0.6, 0.9)),
        )
    )

    assert gates["QUAL-007"].passed is True
    assert not gates["QUAL-007"].blocking


@pytest.mark.parametrize(
    ("grounded", "precision", "expected"), [(0.95, 0.97, True), (0.85, 0.97, False)]
)
def test_judge_gates_appear_only_with_grounding(grounded, precision, expected) -> None:
    assert "QUAL-001" not in _by_requirement(_metrics())

    gates = _by_requirement(_metrics(grounding=Grounding(40, grounded, precision, 0, 40)))

    assert gates["QUAL-001"].passed is expected
    assert gates["QUAL-002"].passed is True
