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
    assert plan["items"] == 321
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

    assert len(injected) == 30
    assert all(item.injected_act != item.act for item in injected)


def test_s0_uses_the_live_format_and_s1_s2_swap_in_the_act_fields() -> None:
    s0, s1, s2 = (format_section(v) for v in Variant)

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
