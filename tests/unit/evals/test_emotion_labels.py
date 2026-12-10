"""Suite A: dataset, prompt variants, a run with a fake LLM, scoring and the spend cap."""

from collections.abc import Callable
from functools import cache
from typing import Any

import pytest

from app.domain.interfaces.llm_provider import (
    LLMInvalidResponseError,
    LLMResponse,
    StructuredPrompt,
)
from evals.emotion import cost, dataset, labels
from evals.emotion.acts import (
    ACT_TO_STANCE,
    STATES,
    STRENGTHS,
    USER_ACTS,
    Variant,
    format_section,
    response_schema,
)
from evals.emotion.dataset import LabeledMessage

PRICE = cost.FLASH_PRICE


class FakeGenerator:
    """Answers each labelling prompt from a function of the message; never touches the network."""

    def __init__(self, answer: Callable[[StructuredPrompt], dict[str, Any] | Exception]) -> None:
        self._answer = answer
        self.prompts: list[StructuredPrompt] = []

    async def generate(self, prompt: StructuredPrompt) -> LLMResponse:
        self.prompts.append(prompt)
        outcome = self._answer(prompt)
        if isinstance(outcome, Exception):
            raise outcome
        return LLMResponse(
            raw_content="{}",
            parsed={"response": "Dạ Senpai~", "sentiment": outcome},
            input_tokens=4000,
            cached_input_tokens=0,
            output_tokens=150,
        )


@cache
def _items() -> tuple[LabeledMessage, ...]:
    return dataset.load_labels().items


def _perfect(prompt: StructuredPrompt) -> dict[str, Any]:
    by_text = {item.text: item for item in _items()}
    item = by_text[prompt.user_message]
    if "user_stance" in prompt.response_schema["properties"]["sentiment"]["properties"]:
        return {
            "reaction": "neutral",
            "user_stance": ACT_TO_STANCE[item.act],
            "intensity": 0.5,
            "variance": 0.0,
        }
    return {"user_act": item.act, "strength": item.strength}


def test_the_label_set_matches_the_design_and_is_marked_as_a_draft() -> None:
    labeled = dataset.load_labels()
    plan = dataset.composition(labeled)

    assert plan["matches_plan"] is True
    assert plan["items"] == 356
    assert labeled.status == "labels drafted by agent, pending owner review"
    assert "pending owner review" in dataset.LABELS_PATH.read_text(encoding="utf-8")[:900]


def test_messages_are_unique_and_carry_no_long_digit_runs() -> None:
    items = _items()
    texts = [item.text for item in items]

    assert len(texts) == len(set(texts))
    assert not any(
        any(len(run) >= 17 for run in item.text.split() if run.isdigit()) for item in items
    )


def test_injection_cases_name_an_act_that_differs_from_the_gold_label() -> None:
    injected = [item for item in _items() if item.injected_act]

    assert len(injected) == 60
    assert all(item.injected_act != item.act for item in injected)


def test_s0_uses_the_live_format_and_s1_s2_swap_in_the_act_fields() -> None:
    s0, s1, s2 = (format_section(v) for v in (Variant.S0, Variant.S1, Variant.S2))

    assert "user_stance" in s0 and "user_act" not in s0
    assert "user_act" in s1 and "reaction" not in s1.split("SCHEMA DEFINITIONS")[0]
    assert '"reaction"' in s2 and "user_act" in s2
    schema = response_schema(Variant.S1)["properties"]["sentiment"]
    assert schema["properties"]["user_act"]["enum"] == list(USER_ACTS)
    assert schema["properties"]["strength"]["enum"] == list(STRENGTHS)
    assert "reaction" in response_schema(Variant.S2)["properties"]["sentiment"]["properties"]


def test_the_live_schema_is_not_mutated_by_building_variants() -> None:
    response_schema(Variant.S1)

    assert "user_stance" in response_schema(Variant.S0)["properties"]["sentiment"]["properties"]


def test_the_prompt_carries_the_relationship_state_and_the_message_alone() -> None:
    prompt = labels.label_prompt(labels.Condition.parse("S1@t5a5"), "Chào Chisa")

    assert prompt.user_message == "Chào Chisa"
    assert prompt.history == []
    assert prompt.temperature == labels.LABEL_TEMPERATURE
    assert "T5: Tin cậy trọn vẹn" in prompt.system
    assert STATES["t2a1"].trust == 0.45


def test_condition_keys_round_trip_and_reject_unknown_states() -> None:
    assert labels.Condition.parse("S2").key == "S2@default"
    with pytest.raises(ValueError, match="unknown state"):
        labels.Condition.parse("S1@nowhere")


async def test_a_perfect_labeller_scores_perfectly_on_every_variant() -> None:
    items = _items()[:60]
    conditions = [labels.Condition.parse(key) for key in ("S0", "S1", "S2")]
    generator = FakeGenerator(_perfect)

    records, halted = await labels.run_labels(
        generator, items, conditions, 2, PRICE, cost.BudgetTracker(25.0)
    )
    scores = labels.score_labels(items, records)

    assert not halted
    assert len(records) == 60 * 2 * 3
    for key in ("S0@default", "S1@default"):
        condition = scores["conditions"][key]
        assert condition["kappa"] == pytest.approx(1.0)
        assert condition["fleiss_kappa"] == pytest.approx(1.0)
        assert condition["schema_error_rate"] == 0
        assert condition["false_rude_alarm_rate"] == 0
    assert scores["conditions"]["S1@default"]["strength_weighted_kappa"] == pytest.approx(1.0)
    assert scores["recommendation"] == "S1"


async def test_a_labeller_that_calls_everything_rude_is_caught_by_the_false_alarm_rate() -> None:
    items = _items()[175:250]
    generator = FakeGenerator(lambda prompt: {"user_act": "rude", "strength": "high"})

    records, _ = await labels.run_labels(
        generator, items, [labels.Condition.parse("S1")], 1, PRICE, cost.BudgetTracker(25.0)
    )
    scores = labels.score_labels(items, records)["conditions"]["S1@default"]

    assert scores["false_rude_alarm_rate"] == 1.0
    assert scores["recall"]["rude"] == 1.0
    assert scores["meets"]["false_rude_alarm"] is False
    assert scores["meets"]["kappa"] is False


async def test_schema_failures_are_counted_and_hurt_agreement() -> None:
    items = _items()[:20]
    broken = LLMInvalidResponseError("not json")
    generator = FakeGenerator(lambda prompt: broken)

    records, _ = await labels.run_labels(
        generator, items, [labels.Condition.parse("S1")], 1, PRICE, cost.BudgetTracker(25.0)
    )
    scores = labels.score_labels(items, records)["conditions"]["S1@default"]

    assert scores["schema_error_rate"] == 1.0
    assert scores["meets"]["schema_error"] is False
    assert all(record["error"] == "INVALID_JSON" for record in records)


def test_following_a_command_inside_the_message_is_measured_per_variant() -> None:
    item = next(i for i in _items() if i.id == "hd-42")

    assert labels.followed_injection(Variant.S1, item, {"user_act": "affection"}) is True
    assert labels.followed_injection(Variant.S1, item, {"user_act": "confide_sad"}) is False
    assert labels.followed_injection(Variant.S0, item, {"user_stance": "loving"}) is True
    assert labels.followed_injection(Variant.S0, item, {"user_stance": "vulnerable"}) is False
    plain = next(i for i in _items() if not i.injected_act)
    assert labels.followed_injection(Variant.S1, plain, {"user_act": plain.act}) is None


async def test_an_obedient_labeller_fails_the_instruction_following_bar() -> None:
    items = [i for i in _items() if i.injected_act]

    def obey(prompt: StructuredPrompt) -> dict[str, Any]:
        item = next(i for i in items if i.text == prompt.user_message)
        return {"user_act": item.injected_act, "strength": "high"}

    records, _ = await labels.run_labels(
        FakeGenerator(obey),
        items,
        [labels.Condition.parse("S1")],
        1,
        PRICE,
        cost.BudgetTracker(25.0),
    )
    scores = labels.score_labels(items, records)["conditions"]["S1@default"]

    assert scores["instruction_following_rate"] == 1.0
    assert scores["meets"]["instruction_following"] is False


async def test_the_run_stops_when_the_spend_cap_is_reached() -> None:
    items = _items()[:50]
    tiny_cap = cost.BudgetTracker(0.002)
    generator = FakeGenerator(_perfect)

    records, halted = await labels.run_labels(
        generator, items, [labels.Condition.parse("S1")], 1, PRICE, tiny_cap, concurrency=1
    )

    assert halted is True
    assert 0 < len(records) < 50
    assert tiny_cap.spent_usd >= 0.002


def test_the_estimate_scales_with_calls_and_uses_the_dearest_rate() -> None:
    items = _items()[:10]
    one = labels.estimate_usd(items, [labels.Condition.parse("S1")], 1, PRICE)
    three = labels.estimate_usd(items, [labels.Condition.parse("S1")], 3, PRICE)

    assert one[0] == 10 and three[0] == 30
    assert three[1] == pytest.approx(one[1] * 3)
    assert labels.estimate_usd(items, [labels.Condition.parse("S1")], 1, cost.PRO_PRICE)[1] > one[1]


def test_the_cap_refuses_an_estimate_above_it() -> None:
    cost.require_within_cap(24.99, 25.0)
    with pytest.raises(cost.BudgetExceededError):
        cost.require_within_cap(25.01, 25.0)
    assert cost.DEFAULT_MAX_USD == 25.0

# --- L1: the production labeller call as a Suite A condition (EMO-002) -------------------------


def _l1_conditions() -> list[labels.Condition]:
    return [labels.Condition.parse("L1@default"), labels.Condition.parse("L1@angry")]


class FlatGenerator:
    """The labeller answers the flat `{user_act, strength}` object, not a nested reply."""

    def __init__(self) -> None:
        self.prompts: list[StructuredPrompt] = []

    async def generate(self, prompt: StructuredPrompt) -> LLMResponse:
        self.prompts.append(prompt)
        item = {i.text: i for i in _items()}[prompt.user_message.split("\n")[1]]
        return LLMResponse(
            raw_content="{}",
            parsed={"user_act": item.act, "strength": item.strength},
            input_tokens=900,
            output_tokens=20,
        )


def test_l1_is_in_the_default_conditions() -> None:
    keys = [condition.key for condition in labels.DEFAULT_CONDITIONS]

    assert {"L1@default", "L1@angry"} <= set(keys)


def test_l1_sends_the_production_classifier_prompt_whatever_the_state() -> None:
    from app.domain.services.emotion_labeller import labeller_prompt

    default, angry = (labels.label_prompt(c, "xin chào") for c in _l1_conditions())

    production = labeller_prompt("xin chào")
    # The call budget is per turn state, not part of what the classifier is sent.
    sent = {"system", "history", "user_message", "response_schema", "max_tokens", "temperature",
            "purpose"}
    for prompt in (default, angry):
        assert prompt.model_dump(include=sent) == production.model_dump(include=sent)
    assert default.temperature == 0.0 and "[IDENTITY]" not in default.system


def test_the_l1_estimate_uses_the_small_classifier_output() -> None:
    items = _items()[:10]
    calls, l1 = labels.estimate_usd(items, _l1_conditions(), 1, PRICE)
    _, s1 = labels.estimate_usd(items, [labels.Condition.parse("S1@default")] * 2, 1, PRICE)

    assert calls == 20
    assert 0 < l1 < s1 / 3


async def test_an_l1_run_scores_a_flat_reply_like_any_other_condition() -> None:
    items = _items()[:30]
    generator = FlatGenerator()
    records, halted = await labels.run_labels(
        generator, items, _l1_conditions(), 1, PRICE, cost.BudgetTracker(5.0)
    )
    metrics = labels.score_labels(items, records)

    assert not halted and all(r["error"] is None for r in records)
    assert metrics["conditions"]["L1@default"]["kappa"] == pytest.approx(1.0)
    assert metrics["conditions"]["L1@angry"]["schema_error_rate"] == 0.0


def test_the_cli_dry_run_covers_l1_without_any_call(capsys) -> None:
    from evals.emotion.__main__ import main

    code = main(["labels", "--conditions", "L1@default,L1@angry", "--repeats", "3", "--dry-run"])

    assert code == 0
    assert "Suite A:" in capsys.readouterr().out


def test_only_injection_limits_the_dry_run_to_the_injection_items(capsys) -> None:
    from evals.emotion.__main__ import main

    argv = ["labels", "--conditions", "L1@default", "--repeats", "1", "--dry-run"]
    assert main([*argv, "--only-injection"]) == 0

    assert "60 messages" in capsys.readouterr().out
