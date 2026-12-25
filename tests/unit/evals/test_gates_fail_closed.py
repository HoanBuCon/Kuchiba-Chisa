"""Owner decision Q1: golden, memory and entity-link gates fail closed and every CLI says so."""

import argparse
from pathlib import Path
from types import SimpleNamespace

import pytest

from evals import __main__ as golden_cli
from evals import reranker_preflight
from evals.entity_link import cli as entity_cli
from evals.entity_link import execute as entity_execute
from evals.entity_link.report import KEEP_OFF, verdict_for
from evals.gates import (
    MIN_BLOCKING_SAMPLE,
    GateResult,
    evaluate_entity_link_gates,
    evaluate_gates,
    evaluate_memory_gates,
    exit_code_for,
)
from evals.memory import execute as memory_execute
from evals.memory.scoring import Outcome, ProbeRecord
from evals.memory.scoring import summarize as summarize_memory
from evals.metrics import wilson_interval
from evals.scoring import CaseResult, Status, summarize
from tests.unit.evals.test_entity_link_e9 import FakeStore

FAILED_BLOCKING = GateResult("overall", "citation_validity", 1.0, None, 0, False, True)


def _case(n: int, category: str = "meta", status: Status = Status.SCORED, **fields) -> CaseResult:
    return CaseResult(f"c{n}", category, status, **fields)


def _golden(results: list[CaseResult]) -> dict[tuple[str, str], GateResult]:
    by_category = {
        name: summarize([r for r in results if r.category == name], set())
        for name in {r.category for r in results}
    }
    gates = evaluate_gates(summarize(results, set()), by_category, results=results)
    return {(g.category, g.metric): g for g in gates}


def test_an_empty_golden_run_fails_every_gate() -> None:
    gates = _golden([])

    assert len(gates) == 8
    assert all(gate.passed is False for gate in gates.values())


def test_a_gated_category_left_out_of_the_run_fails() -> None:
    gates = _golden([_case(1, "lore_single_hop", citations_ok=True)])

    assert gates[("structured", "accuracy_with_errors")].passed is False
    assert gates[("meta", "web_expectation_rate")].passed is False


@pytest.mark.parametrize("status", [Status.ERROR, Status.SKIPPED])
def test_an_unmeasured_case_fails_an_otherwise_perfect_rate(status: Status) -> None:
    results = [_case(n, citations_ok=True, web_ok=True) for n in range(MIN_BLOCKING_SAMPLE)]
    gate = _golden([*results, _case(99, status=status)])[("overall", "citation_validity")]

    assert gate.passed is False and gate.blocking and gate.value == 1.0


def test_a_complete_run_passes() -> None:
    results = [_case(n, citations_ok=True, web_ok=True) for n in range(MIN_BLOCKING_SAMPLE)]
    gates = _golden(results)

    assert gates[("overall", "citation_validity")].passed is True
    assert gates[("meta", "web_expectation_rate")].passed is True


def test_errors_cannot_raise_the_accuracy_a_gate_reads() -> None:
    results = [_case(n, "structured", correct=True) for n in range(3)]
    results += [_case(n, "structured", Status.ERROR) for n in range(3, 6)]

    gate = _golden(results)[("structured", "accuracy_with_errors")]

    assert gate.value == 0.5 and gate.passed is False


def test_a_gate_blocks_by_its_own_denominator_not_the_run_size() -> None:
    results = [_case(n, citations_ok=True if n < 5 else None) for n in range(MIN_BLOCKING_SAMPLE)]

    gate = _golden(results)[("overall", "citation_validity")]

    assert gate.n_scored == 5 and not gate.blocking


def test_losing_every_value_keeps_a_large_gate_blocking() -> None:
    gate = _golden([_case(n) for n in range(MIN_BLOCKING_SAMPLE)])[("overall", "citation_validity")]

    assert gate.passed is False and gate.blocking


def _memory(records: list[ProbeRecord]) -> dict[str, GateResult]:
    summary = summarize_memory(records)
    return {g.metric: g for g in evaluate_memory_gates(summary.overall, summary.by_category)}


def _probe(category: str, outcome: Outcome) -> ProbeRecord:
    return ProbeRecord("mem-x", category, "p", "probe", outcome)


def test_empty_memory_data_fails_every_gate() -> None:
    gates = _memory([])

    assert len(gates) == 5 and all(g.passed is False for g in gates.values())


def test_skipped_probes_fail_the_memory_gate_and_keep_its_size() -> None:
    skipped = [_probe("guest", Outcome.SKIPPED)] * MIN_BLOCKING_SAMPLE

    gate = _memory([_probe("guest", Outcome.PASSED), *skipped])["MEM-007 guest rate"]

    assert gate.passed is False and gate.blocking


def test_entity_link_without_data_fails() -> None:
    assert [g.passed for g in evaluate_entity_link_gates(0, 0, (0, 0))] == [False, False]


def test_an_unmeasured_retrieval_fails_and_blocks_with_enough_questions() -> None:
    gate = evaluate_entity_link_gates(MIN_BLOCKING_SAMPLE, 0, (0, 0))[1]

    assert gate.passed is False and gate.blocking


@pytest.mark.parametrize("controls", [0, 10])
def test_the_flag_is_never_approved_on_missing_or_advisory_data(controls: int) -> None:
    assert verdict_for(evaluate_entity_link_gates(controls, 0), 0.5)[0] == KEEP_OFF


def test_only_a_failed_blocking_gate_changes_the_exit_code() -> None:
    assert exit_code_for(evaluate_entity_link_gates(MIN_BLOCKING_SAMPLE, 0)) == 0
    assert exit_code_for(evaluate_entity_link_gates(10, 1)) == 0
    assert exit_code_for(evaluate_entity_link_gates(MIN_BLOCKING_SAMPLE, 1)) == 6


def test_an_empty_interval_claims_no_certainty() -> None:
    assert wilson_interval(0, 0) == (0.0, 1.0)


async def _no_preflight(*_: object) -> None:
    return None


def _golden_args(tmp_path: Path, *flags: str) -> argparse.Namespace:
    argv = ["run", "--base-url", "http://offline.invalid", "--output", str(tmp_path), *flags]
    return golden_cli._parser().parse_args(argv)


async def test_the_golden_cli_exits_non_zero_on_a_failed_blocking_gate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fake_run(*_: object) -> SimpleNamespace:
        return SimpleNamespace(gates=[FAILED_BLOCKING])

    monkeypatch.setattr(reranker_preflight, "preflight_reranker", _no_preflight)
    monkeypatch.setattr(golden_cli, "run_golden_set", fake_run)
    monkeypatch.setattr(golden_cli, "write_report", lambda *_: (tmp_path / "a", tmp_path / "b"))
    golden = golden_cli.load_golden_set(golden_cli.DEFAULT_DATASET)

    assert await golden_cli._run(golden, _golden_args(tmp_path, "--limit", "1")) == 6


async def test_the_golden_cli_refuses_to_run_no_case(tmp_path: Path) -> None:
    golden = golden_cli.load_golden_set(golden_cli.DEFAULT_DATASET)

    assert await golden_cli._run(golden, _golden_args(tmp_path, "--category", "ask_back")) == 2


def test_the_memory_cli_exits_non_zero_on_a_failed_blocking_gate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fake_suite(*_: object, **__: object) -> SimpleNamespace:
        return SimpleNamespace(gates=[FAILED_BLOCKING], halted=None)

    monkeypatch.setattr(memory_execute, "run_suite", fake_suite)
    monkeypatch.setattr(memory_execute, "write_report", lambda *_: (tmp_path / "a", tmp_path / "b"))
    args = golden_cli._parser().parse_args(["memory", "--dry-run", "--output", str(tmp_path)])

    assert memory_execute.execute(args) == 6


def _entity_args(tmp_path: Path, *flags: str) -> argparse.Namespace:
    argv = ["entity-link", "run", "--corpus-version", "v1", "--output", str(tmp_path), *flags]
    return golden_cli._parser().parse_args([*argv, "--no-golden"])


def test_the_entity_link_cli_exits_non_zero_on_a_failed_blocking_gate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(entity_execute, "FileGoldStore", FakeStore)
    monkeypatch.setattr(entity_execute, "evaluate_entity_link_gates", lambda *_: [FAILED_BLOCKING])

    assert entity_cli.handle(_entity_args(tmp_path, "--limit", "5")) == 6


def test_the_entity_link_cli_refuses_to_run_no_question(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(entity_execute, "FileGoldStore", FakeStore)
    monkeypatch.setattr(entity_execute, "select_queries", lambda *_: [])

    assert entity_cli.handle(_entity_args(tmp_path)) == 2
