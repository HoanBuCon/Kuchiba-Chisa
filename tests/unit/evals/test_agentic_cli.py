"""`python -m evals agentic`: estimate, dry run and cap refusal stay off the network and LLMs."""

import json

import httpx
import pytest

from evals.__main__ import _parser, main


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
    assert "3 cases, 3 turns: worst case 0.0330 USD" in out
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
