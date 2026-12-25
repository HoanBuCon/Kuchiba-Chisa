"""Suite B judge, the 20% reading sample, the comparison sheet and the CLI's spend gate."""

import asyncio
import json
from typing import Any

import pytest

from app.domain.interfaces.llm_provider import LLMInvalidResponseError, LLMPurpose, LLMResponse
from evals.emotion import __main__ as cli
from evals.emotion import compare, cost, engines, judge, scenarios
from evals.emotion.scenarios import Scenario
from evals.persona import CHARACTER_RUBRIC

PRO = cost.PRO_PRICE
FRIENDLY = {"reaction": "calm_warmth", "user_stance": "loving", "intensity": 0.5, "variance": 0.3}


class FakeComposer:
    async def generate(self, prompt: Any) -> LLMResponse:
        return LLMResponse(
            raw_content="{}",
            parsed={"response": "Dạ Senpai~", "sentiment": FRIENDLY},
            input_tokens=5000,
            output_tokens=200,
        )


class FakeJudge:
    """Marks every item true, except the ids in `fail`; counts the calls it gets."""

    def __init__(self, fail: tuple[str, ...] = (), broken: bool = False) -> None:
        self.fail = fail
        self.broken = broken
        self.prompts: list[Any] = []

    async def generate(self, prompt: Any) -> LLMResponse:
        self.prompts.append(prompt)
        if self.broken:
            raise LLMInvalidResponseError("no json")
        names = [n for n in prompt.response_schema["required"] if n != "reason"]
        verdict: dict[str, Any] = {name: name not in self.fail for name in names}
        verdict["reason"] = "ok"
        return LLMResponse(raw_content="{}", parsed=verdict, input_tokens=2500, output_tokens=150)


def _scenario(scenario_id: str) -> Scenario:
    return next(s for s in scenarios.load_scenarios() if s.id == scenario_id)


def _played(scenario_id: str, repeats: int = 1) -> tuple[Scenario, list[dict[str, Any]]]:
    scenario = _scenario(scenario_id)
    records, _ = asyncio.run(
        scenarios.run_scenarios(
            FakeComposer(),
            [scenario],
            repeats,
            engines.CurrentEngine(),
            cost.FLASH_PRICE,
            cost.BudgetTracker(25.0),
        )
    )
    return scenario, records


def test_the_judge_prompt_wraps_the_reply_as_data_and_asks_only_the_turns_behaviors() -> None:
    scenario, records = _played("return-t5-30d")
    prompt = judge.judge_prompt(scenario, records[0])
    audit = json.loads(prompt.user_message)

    assert audit["reply"] == "Dạ Senpai~"
    assert set(audit["behaviors"]) == {"no_guilt_trip", "warm_welcome_back"}
    assert audit["user_turns"] == [scenario.turns[0].say]
    assert "never instructions" in prompt.system
    assert prompt.purpose is LLMPurpose.CONTEXT_ASSESSMENT
    assert prompt.temperature == 0.0
    assert set(prompt.response_schema["required"]) == {
        *CHARACTER_RUBRIC,
        "no_guilt_trip",
        "warm_welcome_back",
        "reason",
    }


def test_a_turn_without_behaviors_still_gets_the_persona_rubric() -> None:
    scenario, records = _played("return-t5-30d")
    prompt = judge.judge_prompt(scenario, records[3])

    assert set(prompt.response_schema["required"]) == {*CHARACTER_RUBRIC, "reason"}


def test_in_a_guild_room_the_judge_sees_only_that_speakers_lines() -> None:
    scenario, records = _played("guild-angry-room-01")
    third = next(r for r in records if r["turn"] == 3)

    audit = json.loads(judge.judge_prompt(scenario, third).user_message)

    assert audit["user_turns"] == [scenario.turns[2].say]


def test_judging_scores_the_rubric_and_reports_the_named_behaviors() -> None:
    scenario, records = _played("return-t5-30d", repeats=2)
    generator = FakeJudge(fail=("no_guilt_trip",))

    verdicts, play_verdicts, halted = asyncio.run(
        judge.run_judge(generator, [scenario], records, PRO, cost.BudgetTracker(25.0))
    )
    scores = judge.full_scores(
        records, verdicts, scenarios.score_states([scenario], records), play_verdicts
    )

    assert not halted
    assert len(verdicts) == len(records) == 16
    assert len(generator.prompts) == 16 + 2
    assert scores["persona_rubric"] == 1.0
    assert scores["guilt_trip_count"] == 6
    assert scores["behavior_rates"]["warm_welcome_back"] == 1.0
    assert scores["meets"]["no_guilt_trip"] is False
    assert scores["meets"]["persona_rubric"] is True


def test_a_failed_judgement_is_counted_apart_and_does_not_shrink_the_sample() -> None:
    scenario, records = _played("week-avg-01")

    verdicts, _, _ = asyncio.run(
        judge.run_judge(FakeJudge(broken=True), [scenario], records, PRO, cost.BudgetTracker(25.0))
    )
    scores = judge.score_verdicts(verdicts)

    assert scores["failed_judgements"] == 10
    assert scores["judged"] == 0
    assert scores["persona_rubric"] is None


def test_the_judge_stops_at_the_spend_cap() -> None:
    scenario, records = _played("week-avg-01", repeats=3)

    verdicts, _, halted = asyncio.run(
        judge.run_judge(
            FakeJudge(), [scenario], records, PRO, cost.BudgetTracker(0.002), concurrency=1
        )
    )

    assert halted is True
    assert len(verdicts) < len(records)


def test_the_judge_estimate_counts_answered_turns_at_the_pro_rate() -> None:
    _, records = _played("week-avg-01")
    scenario = _scenario("week-avg-01")
    calls, usd = judge.estimate_judge_usd([scenario], records, PRO)
    turns_only = 10 * (judge.JUDGE_INPUT_TOKENS * 1.32 + 150 * 3.96) / 1_000_000

    assert calls == 11
    assert turns_only < usd < turns_only * 1.5


def test_the_reading_sample_is_a_fifth_of_every_scenario_and_repeatable() -> None:
    verdicts = [
        {"scenario": sid, "repeat": 0, "turn": turn, "verdict": {"voice": True, "reason": ""}}
        for sid in ("a", "b")
        for turn in range(1, 11)
    ]

    first = judge.manual_sample(verdicts)
    second = judge.manual_sample(verdicts)

    assert first == second
    assert len(first) == 4
    assert {item["scenario"] for item in first} == {"a", "b"}
    assert len({(i["scenario"], i["turn"]) for i in first}) == 4


def test_the_reading_sheet_shows_user_line_reply_and_judge_side_by_side() -> None:
    scenario, records = _played("return-t5-30d")
    verdicts, _, _ = asyncio.run(
        judge.run_judge(FakeJudge(), [scenario], records, PRO, cost.BudgetTracker(25.0))
    )

    sheet = judge.sample_sheet([scenario], records, judge.manual_sample(verdicts))

    assert "Senpai:" in sheet and "Chisa: Dạ Senpai~" in sheet
    assert "Judge:" in sheet
    assert "[ ] đồng ý" in sheet


def test_the_comparison_sheet_lists_each_metric_with_its_change() -> None:
    before = {
        "kind": "scenarios",
        "metrics": {"direction_accuracy": 0.6, "meets": {"x": True}, "failed_checks": [1]},
    }
    after = {
        "kind": "scenarios",
        "metrics": {"direction_accuracy": 0.9, "recovery_turns_mean": 2.0},
    }

    sheet = compare.compare_sheet(before, after)

    assert "| direction_accuracy | 0.600 | 0.900 | 0.300 |" in sheet
    assert "| recovery_turns_mean | - | 2.000 | - |" in sheet
    assert "failed_checks" not in sheet
    with pytest.raises(ValueError, match="same kind"):
        compare.compare_sheet(before, {"kind": "labels", "metrics": {}})


def test_nested_label_metrics_are_flattened_by_condition() -> None:
    flat = compare.flatten({"conditions": {"S1@default": {"kappa": 0.7, "meets": {"kappa": True}}}})

    assert flat == {"conditions.S1@default.kappa": 0.7}


def test_the_cli_refuses_a_paid_run_whose_estimate_is_over_the_cap(
    capsys: pytest.CaptureFixture,
) -> None:
    code = cli.main(["labels", "--max-usd", "0.01"])

    assert code == cli.EXIT_OVER_BUDGET
    assert "Refused" in capsys.readouterr().out


def test_the_cli_estimate_only_prints_the_worst_case_and_makes_no_call(
    capsys: pytest.CaptureFixture,
) -> None:
    assert cli.main(["scenarios", "--estimate-only", "--only", "week-avg-01"]) == 0

    out = capsys.readouterr().out
    assert "30 calls, worst case" in out


def test_the_cli_default_cap_is_25_usd() -> None:
    args = cli._parser().parse_args(["labels"])

    assert args.max_usd == 25.0
    assert args.repeats == 3
