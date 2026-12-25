"""Each paid eval CLI prints its worst case, refuses above the cap and stops under it (COST-002)."""

from __future__ import annotations

import contextlib
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from app.domain.interfaces.llm_provider import LLMResponse, LLMTimeoutError, StructuredPrompt
from evals import judge, paid, persona, translate_queries
from evals.cost import FLASH_PRICE, BudgetExceededError, BudgetTracker, SpendCap
from evals.memory.judge import JudgeFailedError, LlmProbeJudge

VERDICT = {"statements": [], "citations": []}


class _Gateway:
    """Records prompts; `outcome` is a parsed reply or the error every call raises."""

    def __init__(self, outcome: Any, *, input_tokens: int = 0) -> None:
        self.outcome = outcome
        self.input_tokens = input_tokens
        self.prompts: list[StructuredPrompt] = []

    async def generate(self, prompt: StructuredPrompt) -> LLMResponse:
        self.prompts.append(prompt)
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return LLMResponse(
            raw_content="{}",
            parsed=self.outcome,
            model="deepseek-v4-flash",
            input_tokens=self.input_tokens,
        )


def _no_gateway(*_: Any) -> None:
    pytest.fail("a gateway was built although nothing may be spent")


def _prompt() -> StructuredPrompt:
    return StructuredPrompt(
        system="s", history=[], user_message="u", response_schema={}, max_tokens=100
    )


def _report(tmp_path: Path, version: str, *case_ids: str) -> Path:
    cases = [
        {
            "case_id": case_id,
            "status": "scored",
            "abstained": False,
            "answer": "a",
            "citations": [{"evidence_id": "wiki:1:a", "quote": "q"}],
        }
        for case_id in case_ids
    ]
    path = tmp_path / "report.json"
    path.write_text(json.dumps({"dataset_version": version, "cases": cases}), encoding="utf-8")
    return path


def _golden_ids(count: int) -> list[str]:
    golden = judge.load_golden_set(judge.DATASETS[0])
    return [case.id for case in golden.cases[:count]]


def _golden_version() -> str:
    return judge.load_golden_set(judge.DATASETS[0]).dataset_version


def test_default_cap_is_half_a_dollar() -> None:
    assert paid.DEFAULT_MAX_USD == 0.50


async def test_capped_gateway_refuses_a_call_that_would_exceed_the_cap() -> None:
    ceiling = paid.call_ceiling_usd(_prompt(), FLASH_PRICE)
    inner = _Gateway(VERDICT)
    capped = paid.CappedGenerator(inner, FLASH_PRICE, SpendCap(ceiling * 1.5))

    await capped.generate(_prompt())
    with pytest.raises(BudgetExceededError):
        await capped.generate(_prompt())

    assert len(inner.prompts) == 1


@pytest.mark.parametrize("outcome", [VERDICT, LLMTimeoutError()])
async def test_a_call_without_usage_is_charged_its_ceiling(outcome: Any) -> None:
    cap = SpendCap(1.0)
    capped = paid.CappedGenerator(_Gateway(outcome), FLASH_PRICE, cap)
    prompt = _prompt()

    with contextlib.suppress(LLMTimeoutError):
        await capped.generate(prompt)

    assert cap.spent_usd == pytest.approx(paid.call_ceiling_usd(prompt, FLASH_PRICE))


async def test_capped_calls_get_one_attempt_so_the_ceiling_bounds_them() -> None:
    inner = _Gateway(VERDICT)

    await paid.CappedGenerator(inner, FLASH_PRICE, SpendCap(1.0)).generate(_prompt())

    assert inner.prompts[0].call_budget.max_calls == 1


@pytest.mark.parametrize(
    ("extra", "exit_code"), [(["--estimate-only"], 0), (["--max-usd", "0.000001"], 3)]
)
def test_judge_prints_the_estimate_and_spends_nothing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    extra: list[str],
    exit_code: int,
) -> None:
    monkeypatch.setattr(judge, "build_gateway", _no_gateway)
    report = _report(tmp_path, _golden_version(), *_golden_ids(2))

    assert judge.main([str(report), *extra]) == exit_code
    assert "2 calls, worst case" in capsys.readouterr().out


@pytest.mark.parametrize("case_id", ["lore-999999", None])
def test_judge_rejects_a_report_of_another_dataset_before_spending(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case_id: str | None
) -> None:
    monkeypatch.setattr(judge, "build_gateway", _no_gateway)
    version = _golden_version() if case_id else "golden-v0"
    report = _report(tmp_path, version, case_id or _golden_ids(1)[0])

    assert judge.main([str(report)]) == 2
    assert not report.with_suffix(".judged.json").exists()


def test_judge_rejects_an_explicit_dataset_of_another_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(judge, "build_gateway", _no_gateway)
    report = _report(tmp_path, _golden_version(), *_golden_ids(1))

    assert judge.main([str(report), "--dataset", str(judge.DATASETS[1])]) == 2


def test_judge_asks_the_questions_of_the_dataset_named_in_the_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    agentic = judge.load_golden_set(judge.DATASETS[1])
    case = agentic.cases[0]
    inner = _Gateway(VERDICT)
    monkeypatch.setattr(judge, "build_gateway", lambda _: inner)

    assert judge.main([str(_report(tmp_path, agentic.dataset_version, case.id))]) == 0
    assert json.loads(inner.prompts[0].user_message)["question"] == case.turns[-1].message


def test_judge_keeps_unjudged_cases_visible_when_the_cap_stops_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ids = _golden_ids(3)
    # Every reply bills far above its estimate, so the second call no longer fits.
    monkeypatch.setattr(judge, "build_gateway", lambda _: _Gateway(VERDICT, input_tokens=2 * 10**6))
    report = _report(tmp_path, _golden_version(), *ids)

    assert judge.main([str(report)]) == 3

    judged = json.loads(report.with_suffix(".judged.json").read_text(encoding="utf-8"))
    assert judged["summary"]["judged_cases"] == 1
    assert judged["summary"]["failed_cases"] == ids[1:]


def _run_file(tmp_path: Path, count: int) -> Path:
    sample = {
        "id": "s",
        "group": "g",
        "turns": ["hỏi"],
        "expect": "đáp",
        "reply": "Dạ Senpai",
    }
    path = tmp_path / "run.json"
    path.write_text(json.dumps([sample] * count), encoding="utf-8")
    return path


@pytest.mark.parametrize(
    ("extra", "exit_code"), [(["--estimate-only"], 0), (["--max-usd", "0.000001"], 3)]
)
def test_persona_score_spends_nothing_when_told_or_over_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, extra: list[str], exit_code: int
) -> None:
    monkeypatch.setattr(persona, "build_gateway", _no_gateway)
    run_file = _run_file(tmp_path, 2)
    before = run_file.read_text(encoding="utf-8")

    assert persona.main(["score", str(run_file), *extra]) == exit_code
    assert run_file.read_text(encoding="utf-8") == before


@pytest.mark.parametrize(
    ("extra", "exit_code"), [(["--estimate-only", "--max-usd", "1"], 0), ([], 3)]
)
def test_persona_run_charges_every_turn_the_ceiling(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    extra: list[str],
    exit_code: int,
) -> None:
    scenarios = [{"id": "s", "group": "g", "turns": ["a", "b"], "expect": "e"}] * 9
    monkeypatch.setattr(persona, "load_scenarios", lambda: scenarios)
    monkeypatch.setattr(persona, "_run", _no_gateway)
    argv = ["run", "--base-url", "http://test", "--output", str(tmp_path / "o.json"), *extra]

    assert persona.main(argv) == exit_code
    assert "54 calls, worst case 0.5400 USD, cap" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("extra", "exit_code"), [(["--estimate-only"], 0), (["--max-usd", "0.000001"], 3)]
)
def test_translate_queries_spends_nothing_when_told_or_over_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, extra: list[str], exit_code: int
) -> None:
    monkeypatch.setattr(translate_queries, "build_gateway", _no_gateway)
    monkeypatch.setattr(translate_queries, "TRANSLATIONS_PATH", tmp_path / "none.yaml")
    monkeypatch.setattr(translate_queries, "load_translations", lambda _: {})

    assert translate_queries.main(extra) == exit_code
    assert not (tmp_path / "none.yaml").exists()


@pytest.mark.parametrize(("max_usd", "exit_code"), [(0.02, None), (0.01, 3)])
def test_golden_run_cap_counts_every_turn(max_usd: float, exit_code: int | None) -> None:
    cases = [SimpleNamespace(turns=[None, None])]
    args = SimpleNamespace(max_usd=max_usd, estimate_only=False)

    assert paid.check_run_cap(cases, args) == exit_code


def test_golden_run_estimate_only_stops_before_the_run() -> None:
    args = SimpleNamespace(max_usd=1.0, estimate_only=True)

    assert paid.check_run_cap([SimpleNamespace(turns=[None])], args) == 0


async def test_a_failed_memory_judgement_is_still_charged() -> None:
    tracker = BudgetTracker(1.0)
    probe = SimpleNamespace(message="m", rubric="r")
    memory_judge = LlmProbeJudge(_Gateway(LLMTimeoutError()), tracker, FLASH_PRICE)

    with pytest.raises(JudgeFailedError):
        await memory_judge.verdict(probe, [], "a")

    assert tracker.spent_usd > 0
