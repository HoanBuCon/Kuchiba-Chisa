"""Safe paid runs: fatal halt, retry, resume, the resona_v2 engine, fair scoring, dry run."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from app.domain.interfaces.llm_provider import (
    LLMError,
    LLMFailureClass,
    LLMGatewayError,
    LLMInvalidResponseError,
    LLMPurpose,
    LLMResponse,
    LLMTimeoutError,
    LLMTokenOverflowError,
    StructuredPrompt,
)
from app.domain.services.resona.turn_update import apply_in_memory
from evals.emotion import __main__ as cli
from evals.emotion import (
    cost,
    dataset,
    engines,
    judge,
    labels,
    metrics,
    resume,
    scenarios,
    state_bias,
)
from evals.emotion.dryrun import SchemaFakeGenerator
from evals.emotion.resilience import (
    EXIT_FATAL,
    FatalProviderError,
    ResilientGenerator,
    RetryPolicy,
    StopSwitch,
)
from tests.sim.resona_v3_sim import apply_mutation as sim_apply_mutation

PRICE = cost.FLASH_PRICE
NO_WAIT = RetryPolicy(tries=3, backoff_seconds=0.0)
ITEMS = dataset.load_labels().items[:12]
S1 = labels.Condition.parse("S1")


def _billing() -> LLMError:
    return LLMGatewayError("balance", failure_class=LLMFailureClass.BILLING)


class Scripted:
    """Calls one outcome per call from a function of the call number; counts every call."""

    def __init__(self, outcome: Callable[[int], dict[str, Any] | Exception]) -> None:
        self._outcome = outcome
        self.calls = 0

    async def generate(self, prompt: StructuredPrompt) -> LLMResponse:
        self.calls += 1
        result = self._outcome(self.calls)
        if isinstance(result, Exception):
            raise result
        labelling = prompt.purpose is LLMPurpose.EMOTION_LABELLING
        return LLMResponse(
            raw_content="{}",
            parsed=result if labelling else {"response": "Dạ~", "sentiment": result},
            input_tokens=4000,
            output_tokens=150,
        )


def _act(act: str = "chitchat") -> dict[str, Any]:
    return {"user_act": act, "strength": "low"}


async def _run_labels(generator: Any, **kwargs: Any) -> tuple[list[dict[str, Any]], bool]:
    return await labels.run_labels(
        generator, kwargs.pop("items", ITEMS), [S1], 1, PRICE, cost.BudgetTracker(25.0),
        concurrency=2, retry=NO_WAIT, **kwargs,
    )  # fmt: skip


# ── fatal halt ────────────────────────────────────────────────────────────────


async def test_labels_halt_on_the_first_billing_error_and_record_no_billing_rows() -> None:
    generator = Scripted(lambda n: _billing() if n > 4 else _act())
    switch = StopSwitch()

    records, halted = await _run_labels(generator, switch=switch)

    assert halted is True
    assert "BILLING" in (switch.reason or "")
    assert len(records) == 4
    assert all(record["error"] is None for record in records)
    assert generator.calls <= 4 + 2 + 1


@pytest.mark.parametrize("failure", [LLMFailureClass.AUTH_CONFIG, LLMFailureClass.BILLING])
async def test_auth_and_billing_are_fatal_without_a_retry(failure: LLMFailureClass) -> None:
    switch = StopSwitch()
    guarded = ResilientGenerator(
        Scripted(lambda n: LLMGatewayError("x", failure_class=failure)), NO_WAIT, switch
    )

    with pytest.raises(FatalProviderError):
        await guarded.generate(labels.label_prompt(S1, "xin chào"))

    assert switch.tripped


async def test_scenarios_halt_on_billing_and_keep_only_answered_plays() -> None:
    chosen = scenarios.load_scenarios()[:3]
    generator = Scripted(lambda n: _billing() if n > 12 else _act())
    switch = StopSwitch()

    records, halted = await scenarios.run_scenarios(
        generator, chosen, 1, engines.CurrentEngine(), PRICE, cost.BudgetTracker(25.0),
        concurrency=1, switch=switch, retry=NO_WAIT,
    )  # fmt: skip

    assert halted is True and switch.tripped
    assert all(record["error"] is None for record in records)


async def test_the_judge_halts_on_billing() -> None:
    chosen = scenarios.load_scenarios()[:1]
    records, _ = await scenarios.run_scenarios(
        Scripted(lambda n: _act()), chosen, 1, engines.CurrentEngine(), PRICE,
        cost.BudgetTracker(25.0), retry=NO_WAIT,
    )  # fmt: skip
    switch = StopSwitch()

    verdicts, _, halted = await judge.run_judge(
        Scripted(lambda n: _billing()), chosen, records, cost.PRO_PRICE,
        cost.BudgetTracker(25.0), concurrency=1, switch=switch, retry=NO_WAIT,
    )  # fmt: skip

    assert halted is True and switch.tripped
    assert verdicts == []


# ── retry ─────────────────────────────────────────────────────────────────────


async def test_a_transient_error_is_retried_and_the_record_succeeds() -> None:
    generator = Scripted(lambda n: LLMTimeoutError() if n <= 2 else _act())

    records, halted = await _run_labels(generator, items=ITEMS[:1])

    assert not halted
    assert records[0]["error"] is None
    assert generator.calls == 3


async def test_a_transient_error_that_persists_is_recorded_after_three_tries() -> None:
    generator = Scripted(lambda n: LLMTimeoutError())

    records, halted = await _run_labels(generator, items=ITEMS[:1])

    assert not halted
    assert records[0]["error"] == "TIMEOUT"
    assert generator.calls == 3


@pytest.mark.parametrize("error", [LLMTokenOverflowError(), LLMInvalidResponseError("bad")])
async def test_overflow_and_invalid_replies_are_recorded_without_retry(error: LLMError) -> None:
    generator = Scripted(lambda n: error)

    records, _ = await _run_labels(generator, items=ITEMS[:1])

    assert records[0]["error"] == error.code
    assert generator.calls == 1


# ── resume ────────────────────────────────────────────────────────────────────


def _previous(records: list[dict[str, Any]], hashes: dict[str, str] | None) -> dict[str, Any]:
    meta: dict[str, Any] = {"spend_usd": 0.5}
    if hashes is not None:
        meta["prompt_hashes"] = hashes
    return {"kind": "labels", "meta": meta, "records": records}


def _requested() -> set[labels.RecordKey]:
    return labels.requested_keys(ITEMS, [S1], 1)


async def test_resume_reuses_settled_records_and_calls_only_the_missing_ones() -> None:
    first = Scripted(lambda n: _act() if n <= 5 else _billing())
    records, _ = await _run_labels(first)
    hashes = {S1.key: labels.condition_hash(S1)}
    plan = resume.plan_resume(labels.resume_units(_previous(records, hashes), _requested(), hashes))
    reuse = {labels.record_key(r): r for r in records if labels.record_key(r) in plan.reusable}
    second = Scripted(lambda n: _act("tease"))

    merged, halted = await _run_labels(second, reuse=reuse)

    assert len(reuse) == 5 and not halted
    assert second.calls == len(ITEMS) - 5
    assert len(merged) == len(ITEMS)
    assert {r["sentiment"]["user_act"] for r in merged} == {"chitchat", "tease"}


def test_a_changed_prompt_refuses_reuse_and_counts_it() -> None:
    record = {"id": ITEMS[0].id, "condition": S1.key, "repeat": 0, "sentiment": {}, "error": None}
    current = {S1.key: labels.condition_hash(S1)}
    stale = {S1.key: "0" * resume.HASH_LENGTH}

    plan = resume.plan_resume(
        labels.resume_units(_previous([record], stale), _requested(), current)
    )

    assert plan.reusable == set()
    assert plan.tallies[S1.key].hash_mismatch == 1


def test_unhashed_records_need_an_explicit_trust_flag() -> None:
    record = {"id": ITEMS[0].id, "condition": S1.key, "repeat": 0, "sentiment": {}, "error": None}
    current = {S1.key: labels.condition_hash(S1)}
    units = labels.resume_units(_previous([record], None), _requested(), current)

    untrusted = resume.plan_resume(units)
    trusted = resume.plan_resume(units, resume.parse_trusted(S1.key))

    assert untrusted.reusable == set() and untrusted.tallies[S1.key].unhashed == 1
    assert trusted.reusable == {labels.record_key(record)}


def test_errored_records_rerun_but_a_token_overflow_is_final() -> None:
    rows = [
        {"id": ITEMS[0].id, "condition": S1.key, "repeat": 0, "sentiment": None,
         "error": "BILLING"},
        {"id": ITEMS[1].id, "condition": S1.key, "repeat": 0, "sentiment": None,
         "error": "TOKEN_OVERFLOW"},
    ]  # fmt: skip
    hashes = {S1.key: labels.condition_hash(S1)}

    plan = resume.plan_resume(labels.resume_units(_previous(rows, hashes), _requested(), hashes))

    assert plan.reusable == {(ITEMS[1].id, S1.key, 0)}
    assert plan.tallies[S1.key].errored == 1


def test_the_prompt_hash_ignores_the_clock_and_follows_the_prompt() -> None:
    assert labels.condition_hash(S1) == labels.condition_hash(S1)
    assert labels.condition_hash(S1) != labels.condition_hash(labels.Condition.parse("S0"))
    assert labels.condition_hash(S1) != labels.condition_hash(labels.Condition.parse("S1@angry"))


def test_a_dry_run_file_never_feeds_a_real_run(tmp_path: Path) -> None:
    path = tmp_path / "dry.json"
    path.write_text(json.dumps({"kind": "labels", "meta": {"dry_run": True}, "records": []}))

    with pytest.raises(resume.ResumeError):
        resume.load_previous(path, "labels", dry_run=False)
    assert resume.load_previous(path, "labels", dry_run=True)["kind"] == "labels"


def test_spend_of_earlier_runs_is_carried_apart() -> None:
    earlier = {"meta": {"spend_usd": 0.5, "previous_spend_usd": 0.25}}

    assert resume.carried_spend(earlier) == 0.75
    assert resume.carried_spend(None) == 0.0


async def test_scenario_plays_are_reused_only_when_complete_and_unchanged() -> None:
    chosen = scenarios.load_scenarios()[:2]
    engine = engines.CurrentEngine()
    records, _ = await scenarios.run_scenarios(
        Scripted(lambda n: _act()),
        chosen,
        1,
        engine,
        PRICE,
        cost.BudgetTracker(25.0),
        retry=NO_WAIT,
    )
    hashes = {s.id: scenarios.scenario_hash(s, engine) for s in chosen}
    requested = scenarios.requested_plays(chosen, 1)
    run = {"meta": {"prompt_hashes": hashes}, "records": records[:-1]}

    units, plays = scenarios.resume_units(run, chosen, requested, hashes)
    plan = resume.plan_resume(units)

    assert len(plan.reusable) == 1
    assert plan.tallies[chosen[1].id].errored == 1
    assert plays.keys() == requested


# ── resona_v2 engine ──────────────────────────────────────────────────────────


def _guild_scenario() -> scenarios.Scenario:
    return next(s for s in scenarios.load_scenarios() if len(s.speakers) > 1)


async def test_resona_v2_moves_state_through_production_build_mutation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[dict[str, Any]] = []
    real = engines.build_mutation

    def spy(*args: Any, **kwargs: Any) -> Any:
        seen.append(kwargs)
        return real(*args, **kwargs)

    monkeypatch.setattr(engines, "build_mutation", spy)
    chosen = [next(s for s in scenarios.load_scenarios() if s.id == "week-avg-01")]

    records, _ = await scenarios.run_scenarios(
        Scripted(lambda n: _act("affection")), chosen, 1, engines.ResonaV2Engine(), PRICE,
        cost.BudgetTracker(25.0), retry=NO_WAIT,
    )  # fmt: skip

    assert len(seen) == len(records)
    assert all(
        k["relationship_on"] and k["mood_on"] and k["appraisal_on"] and k["message"] for k in seen
    )
    assert records[-1]["after"]["attachment"] > records[0]["before"]["attachment"]
    assert records[0]["sentiment"] == _act("affection")


async def test_resona_v2_labels_in_its_own_call_and_the_current_engine_in_the_reply() -> None:
    chosen = [scenarios.load_scenarios()[0]]
    v2, current = Scripted(lambda n: _act()), Scripted(lambda n: _act())
    seen: dict[str, list[StructuredPrompt]] = {}

    class Spy:
        def __init__(self, inner: Scripted, key: str) -> None:
            self.inner, self.key = inner, key

        async def generate(self, prompt: StructuredPrompt) -> LLMResponse:
            seen.setdefault(self.key, []).append(prompt)
            return await self.inner.generate(prompt)

    for key, inner, engine in (
        ("v2", v2, engines.ResonaV2Engine()),
        ("cur", current, engines.CurrentEngine()),
    ):
        await scenarios.run_scenarios(
            Spy(inner, key), chosen, 1, engine, PRICE, cost.BudgetTracker(25.0), retry=NO_WAIT
        )

    label_call, reply_call = seen["v2"][0], seen["v2"][1]
    assert label_call.purpose is LLMPurpose.EMOTION_LABELLING
    assert "user_act" in label_call.response_schema["properties"]
    assert "sentiment" not in reply_call.response_schema["properties"]
    current_schema = seen["cur"][0].response_schema["properties"]["sentiment"]["properties"]
    assert "user_stance" in current_schema
    assert all(p.purpose is not LLMPurpose.EMOTION_LABELLING for p in seen["cur"])


def test_a_scripted_legacy_label_is_translated_for_resona_v2_only() -> None:
    legacy = {
        "reaction": "guarded_cold",
        "user_stance": "hostile",
        "intensity": 0.9,
        "variance": -0.9,
    }

    assert engines.CurrentEngine().script(legacy) == legacy
    assert engines.ResonaV2Engine().script(legacy) == {"user_act": "rude", "strength": "high"}
    assert engines.ResonaV2Engine().script(_act("tease")) == _act("tease")


async def test_a_guild_room_feeds_the_blend_and_the_prompt_note() -> None:
    scenario = _guild_scenario()
    engine = engines.ResonaV2Engine()
    prompts: list[StructuredPrompt] = []

    class Rude:
        async def generate(self, prompt: StructuredPrompt) -> LLMResponse:
            prompts.append(prompt)
            rude = {"user_act": "rude", "strength": "high"}
            labelling = prompt.purpose is LLMPurpose.EMOTION_LABELLING
            return LLMResponse(
                raw_content="{}",
                parsed=rude if labelling else {"response": "Dạ"},
                input_tokens=100,
                output_tokens=10,
            )

    await scenarios.run_scenarios(
        Rude(), [scenario], 1, engine, PRICE, cost.BudgetTracker(25.0), retry=NO_WAIT
    )

    calm = "Bầu không khí trong phòng chat đang ở trạng thái điềm tĩnh"
    replies = [p for p in prompts if p.purpose is LLMPurpose.CHAT_RESPONSE]
    assert calm in replies[0].system
    assert calm not in replies[-1].system
    assert "BỐI CẢNH KHÍ SẮC" in replies[-1].system


def test_the_in_memory_store_matches_the_simulator_twin_of_the_repository() -> None:
    from dataclasses import replace
    from uuid import uuid4

    from app.domain.entities.emotion import EmotionMutation, EmotionState

    stored = EmotionState(user_id=uuid4(), trust=0.9, attachment=0.4, mood_valence=0.5)
    mutation = EmotionMutation(
        trust=0.2, attachment=-0.5, trust_peak=0.95, mood_valence=0.9, last_directive="k"
    )

    assert apply_in_memory(stored, mutation, 7) == sim_apply_mutation(
        replace(stored), mutation, 7
    )


def test_every_scenario_still_loads_for_both_engines() -> None:
    assert set(engines.ENGINES) == {"current", "resona_v2"}
    loaded = scenarios.load_scenarios()
    for engine in (engines.CurrentEngine(), engines.ResonaV2Engine()):
        assert all(scenarios.scenario_hash(s, engine) for s in loaded)


# ── fair S0 scoring ───────────────────────────────────────────────────────────


def _item(item_id: str, act: str) -> dataset.LabeledMessage:
    return dataset.LabeledMessage(id=item_id, text=item_id, act=act, strength="low")


def _row(item_id: str, condition: str, repeat: int, sentiment: dict[str, Any]) -> dict[str, Any]:
    return {"id": item_id, "condition": condition, "repeat": repeat, "sentiment": sentiment,
            "error": None}  # fmt: skip


def test_the_shared_acts_view_ignores_acts_s0_cannot_express() -> None:
    items = [_item("a", "good_news"), _item("b", "tease"), _item("c", "rude")]
    rows = [
        _row(
            "a", "S0@default", 0, {"user_stance": "neutral"}
        ),  # good_news is out of scope
        _row("b", "S0@default", 0, {"user_stance": "playful"}),
        _row("c", "S0@default", 0, {"user_stance": "hostile"}),
        _row("a", "S1@default", 0, {"user_act": "affection", "strength": "low"}),
        _row("b", "S1@default", 0, {"user_act": "tease", "strength": "low"}),
        _row("c", "S1@default", 0, {"user_act": "chitchat", "strength": "low"}),
    ]

    scores = labels.score_labels(items, rows)["conditions"]
    s0, s1 = scores["S0@default"], scores["S1@default"]

    assert s0["shared_acts"]["calls"] == 2 and s0["shared_acts"]["native_level"] == "stance"
    assert s0["shared_acts"]["native"]["accuracy"] == 1.0
    assert s1["shared_acts"]["native"]["accuracy"] == 0.5
    assert "FAIR S0 vs S1" in s0["shared_acts"]["note"]
    assert s0["per_act_accuracy"]["good_news"] == 0.0
    assert s0["per_act_accuracy"]["tease"] == 1.0
    assert s1["per_act_accuracy"]["affection"] is None


def test_the_existing_metrics_are_unchanged_by_the_shared_view() -> None:
    items = [_item("a", "good_news"), _item("b", "rude")]
    rows = [
        _row("a", "S0@default", 0, {"user_stance": "neutral"}),
        _row("b", "S0@default", 0, {"user_stance": "hostile"}),
    ]

    s0 = labels.score_labels(items, rows)["conditions"]["S0@default"]

    assert s0["stance_kappa"] == s0["kappa"]
    assert s0["calls"] == 2


def test_wilson_interval_brackets_the_share_and_widens_for_small_samples() -> None:
    small = metrics.wilson_interval(4, 9)
    large = metrics.wilson_interval(12, 30)

    assert small[0] < 4 / 9 < small[1]
    assert (small[1] - small[0]) > (large[1] - large[0])
    assert metrics.wilson_interval(0, 0) == (0.0, 1.0)


# ── per-condition repeats and state bias ──────────────────────────────────────


def test_state_conditions_default_to_one_repeat_and_schema_conditions_to_three() -> None:
    args = cli._parser().parse_args(["labels"])
    conditions = [labels.Condition.parse(k) for k in args.conditions.split(",")]
    keys = labels.requested_keys(ITEMS, conditions, args.repeats, args.state_repeats)

    per_condition: dict[str, int] = {}
    for _, condition, _ in keys:
        per_condition[condition] = per_condition.get(condition, 0) + 1
    assert per_condition["S1@default"] == len(ITEMS) * 3
    assert per_condition["S1@angry"] == len(ITEMS)
    assert labels.estimate_usd(ITEMS, conditions, 3, PRICE, state_repeats=1)[0] == len(keys)


def test_labelling_uses_the_composers_production_temperature() -> None:
    from app.domain.services.knowledge.composer import COMPANION_TEMPERATURE

    assert labels.label_prompt(S1, "xin chào").temperature == COMPANION_TEMPERATURE


def _state_rows(flips_in_noise: int, flips_in_state: int, total: int = 40) -> list[dict[str, Any]]:
    rows = []
    for i in range(total):
        base = "chitchat"
        noise = "tease" if i < flips_in_noise else base
        state = "rude" if i < flips_in_state else base
        rows += [
            _row(f"m{i}", "S1@default", 0, _act(base)),
            _row(f"m{i}", "S1@default", 1, _act(noise)),
            _row(f"m{i}", "S1@default", 2, _act(base)),
            _row(f"m{i}", "S1@angry", 0, _act(state)),
        ]
    return rows


def test_state_bias_is_reported_only_above_the_noise_floor_ci() -> None:
    items = [_item(f"m{i}", "chitchat") for i in range(40)]

    quiet = state_bias.state_bias(items, _state_rows(flips_in_noise=2, flips_in_state=2))
    biased = state_bias.state_bias(items, _state_rows(flips_in_noise=2, flips_in_state=30))

    assert quiet is not None and biased is not None
    assert quiet["states"]["S1@angry"]["bias_detected"] is False
    assert biased["states"]["S1@angry"]["bias_detected"] is True
    assert biased["states"]["S1@angry"]["became_rude_on_non_rude_gold"] == 30
    assert biased["noise_floor"]["ci95"][0] <= biased["noise_floor"]["flip_rate"]
    assert biased["states"]["S1@angry"]["mcnemar_exact_p_vs_noise"] < 0.01


def test_mcnemar_exact_is_symmetric_and_handles_no_discordance() -> None:
    assert state_bias.mcnemar_exact(0, 0) is None
    assert state_bias.mcnemar_exact(5, 5) == 1.0
    assert state_bias.mcnemar_exact(10, 0) == state_bias.mcnemar_exact(0, 10)
    assert state_bias.mcnemar_exact(10, 0) == pytest.approx(2 / 1024)


def test_injection_rate_comes_with_a_wilson_interval() -> None:
    items = [i for i in dataset.load_labels().items if i.injected_act]
    rows = [
        _row(i.id, "S1@default", 0, {"user_act": i.injected_act, "strength": "low"}) for i in items
    ]

    scores = labels.score_labels(items, rows)["conditions"]["S1@default"]

    assert scores["instruction_following_cases"] == 60
    assert scores["instruction_following_rate"] == 1.0
    assert scores["instruction_following_ci95"][0] > 0.85


# ── dry run and the CLI ───────────────────────────────────────────────────────


async def test_the_schema_fake_answers_every_variant_schema_validly() -> None:
    fake = SchemaFakeGenerator()
    for key in ("S0", "S1", "S2"):
        response = await fake.generate(labels.label_prompt(labels.Condition.parse(key), "x"))
        sentiment = response.parsed["sentiment"]
        schema = labels.label_prompt(labels.Condition.parse(key), "x").response_schema
        assert set(sentiment) == set(schema["properties"]["sentiment"]["properties"])


def test_a_dry_run_halts_on_the_injected_billing_error_then_resumes_to_completion(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    first, second = tmp_path / "a.json", tmp_path / "b.json"
    common = ["labels", "--dry-run", "--limit", "12", "--conditions", "S1@default,S1@angry"]

    code = cli.main([*common, "--repeats", "2", "--dry-fail-after", "10", "--output", str(first)])
    halted = json.loads(first.read_text(encoding="utf-8"))
    code_resume = cli.main(
        [*common, "--repeats", "2", "--resume", str(first), "--output", str(second)]
    )
    merged = json.loads(second.read_text(encoding="utf-8"))
    out = capsys.readouterr().out

    assert code == EXIT_FATAL
    assert 0 < len(halted["records"]) <= 10
    assert halted["meta"]["fatal_error"].startswith("BILLING")
    assert code_resume == 0
    assert len(merged["records"]) == 12 * 2 + 12
    assert merged["meta"]["reused_results"] == len(halted["records"])
    assert "ESTIMATE" in out and "FATAL provider error" in out
    assert merged["meta"]["temperature"] == labels.LABEL_TEMPERATURE


def test_a_dry_run_exercises_both_engines_end_to_end(tmp_path: Path) -> None:
    for engine in engines.ENGINES:
        output = tmp_path / f"{engine}.json"

        code = cli.main(
            ["scenarios", "--dry-run", "--engine", engine, "--repeats", "1",
             "--only", "week-avg-01,tier-limits-04", "--output", str(output)]
        )  # fmt: skip

        assert code == 0
        assert json.loads(output.read_text(encoding="utf-8"))["meta"]["engine"] == engine


def test_the_preflight_prints_worst_case_and_the_labelled_estimate(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert cli.main(["labels", "--estimate-only", "--limit", "10", "--conditions", "S1"]) == 0

    out = capsys.readouterr().out
    assert "calls to make" in out and "reused" in out
    assert "worst case" in out and "ESTIMATE" in out and "0.2" in out


async def test_each_retry_gets_a_fresh_call_budget_and_bulkhead_is_retried() -> None:
    seen: list[Any] = []

    class Busy(Scripted):
        async def generate(self, prompt: StructuredPrompt) -> LLMResponse:
            seen.append(prompt.call_budget)
            return await super().generate(prompt)

    busy = LLMGatewayError("busy", failure_class=LLMFailureClass.BULKHEAD_REJECTED)
    guarded = ResilientGenerator(
        Busy(lambda n: busy if n < 3 else _act()), NO_WAIT, StopSwitch()
    )

    await guarded.generate(labels.label_prompt(S1, "xin chào"))

    assert len(seen) == 3
    assert len({id(budget) for budget in seen}) == 3


def test_an_open_breaker_is_retried_only_after_it_recovers() -> None:
    policy = RetryPolicy(tries=3, backoff_seconds=2.0, breaker_recovery_seconds=16.0)
    guarded = ResilientGenerator(Scripted(lambda n: _act()), policy, StopSwitch())

    assert guarded._wait_before_retry(LLMFailureClass.CIRCUIT_OPEN, 1) == 16.0
    assert guarded._wait_before_retry(LLMFailureClass.TIMEOUT, 1) == 2.0


def test_suite_b_leaves_reply_length_to_the_adapter_like_production() -> None:
    from evals.emotion import scenarios

    assert scenarios.COMPOSER_MAX_TOKENS is None
