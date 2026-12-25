"""Agentic run: mode selection over HTTP, cost lookup, spend cap, baseline and report (COST-002)."""

import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from app.domain.interfaces.llm_provider import LLMResponse
from evals.agentic.cost import JUDGE_CASE_USD, SpendCap
from evals.agentic.dryrun import DryRunTarget
from evals.agentic.judging import judge_results
from evals.agentic.report import render_markdown, write_agentic_report
from evals.agentic.runner import load_baseline, run_agentic
from evals.agentic.usage import MeteredTarget, TurnUsage, total_usage
from evals.dataset import GoldenSet, load_golden_set
from evals.scoring import CaseResult, Status
from evals.targets import HttpChatV2Target, Observation, TargetError, UnsupportedCaseError

AGENTIC_V1 = Path("data/evaluations/agentic_v1/agentic_v1.yaml")
THREAD = "11111111-1111-1111-1111-111111111111"


def _sse(*events) -> str:
    return "".join(f"event: {e}\ndata: {json.dumps(d)}\n\n" for e, d in events)


def _client(mode_effective: str, status: str = "answered") -> tuple[httpx.AsyncClient, list]:
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.headers.get("authorization"), json.loads(request.content)))
        started = {
            "thread_id": THREAD,
            "mode_effective": mode_effective,
            "downgrade_reason": "not_entitled",
        }
        return httpx.Response(
            200,
            text=_sse(
                ("turn.started", started),
                ("agent.step", {"step": 1, "tool": "plan", "status": "running"}),
                ("agent.step", {"step": 2, "tool": "web_search", "status": "running"}),
                ("turn.completed", {"response": "Hỏi lại?", "status": status, "citations": []}),
            ),
        )

    return httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://t"), seen


@pytest.fixture(scope="module")
def golden() -> GoldenSet:
    return load_golden_set(AGENTIC_V1)


async def test_agentic_mode_is_requested_with_the_callers_token_and_the_api_field(golden) -> None:
    client, seen = _client("agentic", status="interrupted")
    target = HttpChatV2Target(client, bearer_token="chat-token", mode_override="agentic")

    observation = await target.answer(golden.cases[0])

    authorization, body = seen[0]
    assert authorization == "Bearer chat-token"
    assert body["mode_override"] == "agentic"
    assert target.name == "chisa-v2-http-agentic"
    assert observation.interrupted is True
    assert observation.steps == (("plan", "running"), ("web_search", "running"))
    assert observation.raw["thread_id"] == THREAD
    assert len(observation.raw["turn_ids"]) == 1


async def test_a_silent_downgrade_is_an_error_not_an_advanced_answer(golden) -> None:
    client, _ = _client("advanced")

    with pytest.raises(TargetError, match="not_entitled"):
        await HttpChatV2Target(client, bearer_token="t", mode_override="agentic").answer(
            golden.cases[0]
        )


async def test_default_target_sends_no_mode_override(golden) -> None:
    client, seen = _client("advanced")

    await HttpChatV2Target(client, bearer_token="t").answer(golden.cases[0])

    assert "mode_override" not in seen[0][1]


class _Source:
    def __init__(self, usage: TurnUsage | None) -> None:
        self.usage_value, self.asked = usage, []

    async def usage(self, thread_id, turn_ids):
        self.asked.append((thread_id, list(turn_ids)))
        return self.usage_value


class _Inner:
    name = "inner"

    async def answer(self, case):
        return Observation("x", raw={"thread_id": THREAD, "turn_ids": ["t-1"]})


async def test_metered_target_adds_the_stored_cost_and_calls(golden) -> None:
    source = _Source(TurnUsage(0.0042, 3, 2))

    observation = await MeteredTarget(_Inner(), source).answer(golden.cases[0])

    assert (observation.cost_usd, observation.llm_calls) == (0.0042, 3)
    assert observation.raw["tool_calls"] == 2
    assert source.asked == [(THREAD, ["t-1"])]


async def test_metered_target_leaves_the_cost_unknown_when_the_row_is_missing(golden) -> None:
    observation = await MeteredTarget(_Inner(), _Source(None)).answer(golden.cases[0])

    assert observation.cost_usd is None


class _Priced:
    """Answers every case with a fixed cost; None means the price could not be read."""

    def __init__(self, cost: float | None, name: str = "priced") -> None:
        self.name, self._cost = name, cost
        self.calls = 0

    async def answer(self, case):
        self.calls += 1
        return Observation("x", abstained=False, cost_usd=self._cost, steps=())


async def _run(golden, target, cap, cases=None, **extra):
    return await run_agentic(
        golden=golden,
        cases=cases or golden.cases,
        agentic_target=target,
        advanced_target=extra.get("advanced"),
        baseline_results=extra.get("baseline"),
        cap=cap,
        judge=None,
        dry_run=False,
    )


async def test_cap_stops_the_run_before_the_next_case_could_pass_it(golden) -> None:
    target = _Priced(0.004)
    cap = SpendCap(0.025)

    report = await _run(golden, target, cap)

    assert target.calls == 4
    assert cap.spent_usd == pytest.approx(0.016)
    assert report.stopped_by_cap and len(report.agentic.cases) == 4
    assert cap.spent_usd <= 0.025


async def test_an_unpriced_turn_is_charged_its_worst_case(golden) -> None:
    cap = SpendCap(0.025)

    await _run(golden, _Priced(None), cap)

    assert cap.spent_usd == pytest.approx(0.02)


async def test_dry_run_spends_nothing_and_pairs_a_baseline(golden) -> None:
    cap = SpendCap(1.0)

    report = await run_agentic(
        golden=golden,
        cases=golden.cases,
        agentic_target=DryRunTarget("agentic"),
        advanced_target=DryRunTarget("advanced"),
        baseline_results=None,
        cap=cap,
        judge=None,
        dry_run=True,
    )

    assert report.baseline_source == "run" and not report.stopped_by_cap
    assert report.metrics.qual_007.n_paired == 16
    assert report.metrics.qual_007.gain is not None and report.metrics.qual_007.gain > 0.15
    assert report.metrics.ask_user.asked_when_expected == 1.0


async def test_report_round_trips_a_baseline_and_hides_answers_in_markdown(
    golden, tmp_path
) -> None:
    first = await run_agentic(
        golden=golden,
        cases=golden.cases,
        agentic_target=DryRunTarget("agentic"),
        advanced_target=DryRunTarget("advanced"),
        baseline_results=None,
        cap=SpendCap(1.0),
        judge=None,
        dry_run=True,
    )
    json_path, markdown_path = write_agentic_report(first, tmp_path, "run")

    baseline = load_baseline(json_path, golden, dry_run=True)
    second = await run_agentic(
        golden=golden,
        cases=golden.cases,
        agentic_target=DryRunTarget("agentic"),
        advanced_target=None,
        baseline_results=baseline,
        cap=SpendCap(1.0),
        judge=None,
        dry_run=True,
    )

    assert second.baseline_source == "report"
    assert second.metrics.qual_007.gain == first.metrics.qual_007.gain
    markdown = markdown_path.read_text(encoding="utf-8")
    assert "DRY RUN" in markdown and "QUAL-007" in markdown
    assert "Bạn muốn hỏi" not in markdown
    assert render_markdown(second).count("| agent-") == len(golden.cases)


def test_a_report_without_a_baseline_cannot_be_loaded(golden, tmp_path) -> None:
    path = tmp_path / "r.json"
    path.write_text(json.dumps({"advanced": None}), encoding="utf-8")

    with pytest.raises(ValueError, match="no advanced baseline"):
        load_baseline(path, golden, dry_run=False)


@pytest.mark.parametrize(
    ("changed", "reason"),
    [({"dataset_version": "agentic-v0"}, "another dataset"), ({"dry_run": True}, "dry run")],
)
def test_a_stale_or_synthetic_baseline_is_refused(golden, tmp_path, changed, reason) -> None:
    payload = {
        "dataset_version": golden.dataset_version,
        "source_snapshot": golden.source_snapshot,
        "dry_run": False,
        "advanced": {"cases": []},
    }
    path = tmp_path / "r.json"
    path.write_text(json.dumps({**payload, **changed}), encoding="utf-8")

    with pytest.raises(ValueError, match=reason):
        load_baseline(path, golden, dry_run=False)


async def test_an_exhausted_cap_runs_no_baseline_case(golden) -> None:
    baseline = _Priced(0.001, "advanced")

    report = await _run(golden, _Priced(0.009), SpendCap(0.012), advanced=baseline)

    assert baseline.calls == 0
    assert report.advanced is None and report.stopped_by_cap


async def test_a_reply_without_turn_started_is_not_scored_as_the_requested_mode(golden) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=_sse(("turn.completed", {"response": "x"})))

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://t")

    with pytest.raises(TargetError, match="not confirmed"):
        await HttpChatV2Target(client, bearer_token="t", mode_override="agentic").answer(
            golden.cases[0]
        )


async def test_a_truncated_stream_is_a_case_error(golden) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text='event: turn.started\ndata: {"thread')

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://t")

    with pytest.raises(TargetError, match="JSONDecodeError"):
        await HttpChatV2Target(client, bearer_token="t").answer(golden.cases[0])


@pytest.mark.parametrize(
    "rows",
    [
        [],
        [SimpleNamespace(cost_usd=None, llm_calls=1, tool_calls=0)],
        [SimpleNamespace(cost_usd=0.0, llm_calls=2, tool_calls=0)],
    ],
)
def test_a_missing_or_zero_priced_turn_has_no_known_cost(rows) -> None:
    assert total_usage(rows, 1) is None


def test_stored_turns_add_up() -> None:
    rows = [
        SimpleNamespace(cost_usd=0.002, llm_calls=2, tool_calls=1),
        SimpleNamespace(cost_usd=0.0, llm_calls=0, tool_calls=0),
    ]

    assert total_usage(rows, 2) == TurnUsage(0.002, 2, 1)


class _Judge:
    """Supports everything and reports the usage it was built with."""

    def __init__(self, input_tokens: int) -> None:
        self.input_tokens, self.calls = input_tokens, 0

    async def generate(self, prompt):
        self.calls += 1
        parsed = {"statements": [{"text": "a", "supported": True, "serious": False}]}
        return LLMResponse(
            raw_content="", parsed={**parsed, "citations": []}, input_tokens=self.input_tokens
        )


def _cited(quote: str) -> CaseResult:
    citations = ({"evidence_id": "e", "tier": "canon", "quote": quote},)
    return CaseResult(
        "c-001", "multi_hop", Status.SCORED, abstained=False, answer="a", citations=citations
    )


async def test_a_judge_reply_without_usage_is_charged_not_free() -> None:
    cap = SpendCap(1.0)

    grounding = await judge_results([_cited("q")], {"c-001": "?"}, _Judge(0), cap)

    assert cap.spent_usd == pytest.approx(JUDGE_CASE_USD)
    assert grounding.judgeable_cases == grounding.judged_cases == 1


async def test_a_long_prompt_that_could_pass_the_cap_is_not_sent() -> None:
    judge = _Judge(10)
    result = _cited("lore " * 800)
    result = replace(result, citations=result.citations * 40)

    grounding = await judge_results([result], {"c-001": "?"}, judge, SpendCap(JUDGE_CASE_USD))

    assert judge.calls == 0
    assert (grounding.judged_cases, grounding.judgeable_cases) == (0, 1)


async def test_skipped_cases_are_not_charged(golden) -> None:
    class _Skips:
        name = "skips"

        async def answer(self, case):
            raise UnsupportedCaseError("no")

    cap = SpendCap(1.0)

    report = await _run(golden, _Skips(), cap)

    assert cap.spent_usd == 0.0
    assert all(result.status is Status.SKIPPED for result in report.agentic.cases)
