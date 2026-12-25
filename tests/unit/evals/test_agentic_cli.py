"""`python -m evals agentic`: estimate, dry run and cap refusal stay off the network and LLMs."""

import json
from types import SimpleNamespace

import httpx
import pytest

from evals.__main__ import _parser, main
from evals.agentic import cli
from evals.gates import MIN_BLOCKING_SAMPLE, GateResult, bounded_gate


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("the offline commands must not open a connection")

    monkeypatch.setattr(httpx.AsyncClient, "send", refuse)
    monkeypatch.delenv("EVAL_AGENTIC_TOKEN", raising=False)


def test_estimate_only_prints_the_worst_case_and_runs_nothing(capsys, tmp_path) -> None:
    code = main(["agentic", "--estimate-only", "--limit", "3", "--output", str(tmp_path)])

    out = capsys.readouterr().out
    assert code == 0
    assert "3 cases, 3 turns: worst case 0.0600 USD" in out
    assert list(tmp_path.iterdir()) == []


def test_estimate_includes_the_judge_when_asked(capsys) -> None:
    main(["agentic", "--estimate-only", "--limit", "3", "--judge", "--mode", "agentic"])

    out = capsys.readouterr().out
    assert "baseline 0.0000" in out and "judge 0.0000" not in out


def test_an_estimate_above_the_cap_refuses_to_start(capsys, tmp_path) -> None:
    code = main(["agentic", "--dry-run", "--max-usd", "0.01", "--output", str(tmp_path)])

    assert code == 3
    assert "Refusing to start" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []


def test_dry_run_writes_a_labelled_report_without_a_server_or_token(capsys, tmp_path) -> None:
    code = main(["agentic", "--dry-run", "--judge", "--output", str(tmp_path)])

    out = capsys.readouterr().out
    reports = sorted(path.name for path in tmp_path.iterdir())
    assert code == 0
    assert reports and all("-dry-run-" in name for name in reports)
    assert "QUAL-007" in out and "Spent 0.00000 of 1.00 USD" in out
    payload = json.loads(next(path for path in tmp_path.glob("*.json")).read_text(encoding="utf-8"))
    assert payload["dry_run"] is True and payload["metrics"]["grounding"]["judged_cases"] > 0


def test_dry_run_runs_every_case_and_gate_end_to_end(capsys, tmp_path) -> None:
    main(["agentic", "--dry-run", "--judge", "--output", str(tmp_path)])

    payload = json.loads(next(tmp_path.glob("*.json")).read_text(encoding="utf-8"))
    gated = {gate["requirement"].split(",")[0] for gate in payload["gates"] if gate["requirement"]}
    failed = [g for g in payload["gates"] if g["requirement"] and not g["passed"]]
    assert len(payload["agentic"]["cases"]) == len(payload["advanced"]["cases"]) == 28
    assert {case["status"] for case in payload["agentic"]["cases"]} == {"scored"}
    assert gated == {
        "QUAL-001",
        "QUAL-002",
        "QUAL-007",
        "COST-002",
        "PERF-006",
        "AGT-008",
        "ADR-0009",
    }
    assert failed == [] and not payload["stopped_by_cap"]
    assert "QUAL-001" in capsys.readouterr().out


def test_an_unreadable_baseline_is_a_usage_error(capsys, tmp_path) -> None:
    code = main(["agentic", "--dry-run", "--baseline-report", str(tmp_path / "no.json")])

    assert code == 2
    assert "Unusable baseline" in capsys.readouterr().err


def test_a_live_run_needs_a_server_and_a_token(capsys, tmp_path) -> None:
    code = main(["agentic", "--limit", "1", "--output", str(tmp_path)])

    assert code == 2
    assert "EVAL_AGENTIC_TOKEN" in capsys.readouterr().err


def test_filters_reuse_the_golden_selection(capsys) -> None:
    main(["agentic", "--estimate-only", "--split", "holdout", "--category", "ask_back"])

    assert "1 cases, 1 turns" in capsys.readouterr().out


def test_existing_run_command_still_defaults_to_the_golden_set() -> None:
    args = _parser().parse_args(["run", "--base-url", "http://x"])

    assert args.dataset is None


def _gate(value: float, cases: int) -> GateResult:
    return bounded_gate(
        "latency",
        "p95_ms",
        10.0,
        value,
        cases,
        n_expected=cases,
        requirement="PERF-006",
        ceiling=True,
    )


def _finish(gate: GateResult, monkeypatch, tmp_path) -> int:
    paths = (tmp_path / "r.json", tmp_path / "r.md")
    monkeypatch.setattr(cli, "write_agentic_report", lambda *_: paths)
    report = SimpleNamespace(
        dataset_version="v",
        agentic=SimpleNamespace(target="t"),
        gates=[gate],
        spent_usd=0.0,
        max_usd=1.0,
    )
    return cli._finish(report, SimpleNamespace(output=tmp_path))


@pytest.mark.parametrize(
    ("value", "cases", "exit_code"),
    [(20.0, MIN_BLOCKING_SAMPLE, 6), (1.0, MIN_BLOCKING_SAMPLE, 0), (20.0, 5, 0)],
)
def test_only_a_failed_blocking_gate_exits_six(
    monkeypatch, tmp_path, value: float, cases: int, exit_code: int
) -> None:
    assert _finish(_gate(value, cases), monkeypatch, tmp_path) == exit_code


@pytest.mark.parametrize("value", [1.0, 20.0])
def test_a_small_sample_is_printed_as_advisory_without_a_verdict(
    capsys, monkeypatch, tmp_path, value: float
) -> None:
    _finish(_gate(value, 5), monkeypatch, tmp_path)

    line = capsys.readouterr().out.splitlines()[0]
    assert line == f"PERF-006: p95_ms {value} (need <= 10, n=5/5): advisory"
