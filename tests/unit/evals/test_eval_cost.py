"""Pins the estimates, cap decisions and judge model routing shared by the paid eval suites."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.config.settings import settings
from app.domain.interfaces.llm_provider import LLMResponse
from evals import cost
from evals.agentic import cost as agentic_cost
from evals.emotion import cost as emotion_cost
from evals.emotion import gateway
from evals.memory import cli as memory_cli
from evals.memory import plan as memory_plan
from evals.memory.runner import TurnSpend


def _cases(count: int, turns: int = 1) -> list[SimpleNamespace]:
    return [SimpleNamespace(turns=[None] * turns) for _ in range(count)]


def test_suite_default_caps() -> None:
    defaults = (
        emotion_cost.DEFAULT_MAX_USD,
        agentic_cost.DEFAULT_MAX_USD,
        memory_cli.DEFAULT_MAX_USD,
    )

    assert defaults == (25.0, 1.0, 2.0)


def test_agentic_estimate() -> None:
    estimate = agentic_cost.estimate_run(_cases(28), baseline=True, judge=True)

    assert estimate.agentic_usd == estimate.baseline_usd == pytest.approx(0.28)
    assert estimate.judge_usd == pytest.approx(0.1176)
    assert estimate.worst_case_usd == pytest.approx(0.6776)


def test_agentic_refusal_message() -> None:
    estimate = agentic_cost.estimate_run(_cases(1), baseline=False, judge=False)

    agentic_cost.require_within_cap(estimate, estimate.worst_case_usd)
    with pytest.raises(emotion_cost.BudgetExceededError) as refused:
        agentic_cost.require_within_cap(estimate, 0.001)

    assert str(refused.value) == "worst-case cost 0.0100 USD is above the cap 0.0010 USD"


def test_emotion_refusal_message() -> None:
    emotion_cost.require_within_cap(2.0, 2.0)
    with pytest.raises(emotion_cost.BudgetExceededError) as refused:
        emotion_cost.require_within_cap(2.5, 2.0)

    assert str(refused.value) == "estimated worst-case cost 2.50 USD is above the cap 2.00 USD"


def test_memory_plan(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "DEEPSEEK_MODEL", "deepseek-v4-flash")
    scenarios = [SimpleNamespace(turn_count=49, probe_count=26)]

    judged = memory_plan.build_plan(scenarios, judged=True)
    unjudged = memory_plan.build_plan(scenarios, judged=False)

    assert judged.per_turn_usd == pytest.approx(0.00624)
    assert judged.worst_case_usd == pytest.approx(0.31746)
    assert judged.expected_usd == pytest.approx(0.063492)
    assert unjudged.worst_case_usd == pytest.approx(0.30576)


def test_memory_turns_stop_only_once_the_cap_is_already_reached() -> None:
    spend = TurnSpend(emotion_cost.BudgetTracker(0.01), 0.006)

    spend.before_turn()
    spend.before_turn()
    with pytest.raises(emotion_cost.BudgetExceededError) as refused:
        spend.before_turn()

    assert spend.turns == 2
    assert spend.tracker.spent_usd == pytest.approx(0.012)
    assert str(refused.value) == "spent 0.01 USD, the cap 0.01 USD is reached"


def test_tracker_charges_real_usage_and_refuses_at_the_cap() -> None:
    tracker = emotion_cost.BudgetTracker(1.5)
    response = LLMResponse(
        raw_content="", parsed={}, model="m", input_tokens=1_000_000, output_tokens=1_000_000
    )

    tracker.ensure_room()
    tracker.charge(emotion_cost.FLASH_PRICE, response)

    assert tracker.spent_usd == pytest.approx(1.5)
    with pytest.raises(emotion_cost.BudgetExceededError):
        tracker.ensure_room()


def test_agentic_cap_fits_exactly_and_charges_an_unpriced_turn_its_worst_case() -> None:
    cap = agentic_cost.SpendCap(0.02)

    cap.charge(None, 0.01)

    assert cap.spent_usd == pytest.approx(0.01)
    assert cap.allows(0.01)
    assert not cap.allows(0.0101)
    cap.charge(0.0, 0.01)
    assert cap.spent_usd == pytest.approx(0.01)


@pytest.mark.parametrize("model", ["deepseek-v4-pro", "deepseek-v4-flash"])
def test_judge_model_override_reaches_the_adapter_and_leaves_settings_alone(
    monkeypatch: pytest.MonkeyPatch, model: str
) -> None:
    monkeypatch.setattr(settings, "DEEPSEEK_MODEL", "deepseek-v4-flash")
    monkeypatch.setattr(settings, "DEEPSEEK_API_KEY", "test-placeholder")
    monkeypatch.setattr(settings, "LLM_ENABLED_PROVIDERS", "deepseek")
    monkeypatch.setattr(settings, "LLM_PROVIDER", "deepseek")
    monkeypatch.setattr(settings, "LLM_FALLBACK_PROVIDERS", "")

    built = gateway.build_gateway(SimpleNamespace(), model)

    adapters = {candidate.adapter for candidate in built._providers}
    assert [adapter._model for adapter in adapters] == [model]
    assert settings.DEEPSEEK_MODEL == "deepseek-v4-flash"


@pytest.mark.parametrize(
    ("model", "price"),
    [
        ("deepseek-v4-flash", cost.FLASH_PRICE),
        ("deepseek-v4-flash-vision-exp", cost.FLASH_PRICE),
        ("DeepSeek-V4-Pro", cost.PRO_PRICE),
    ],
)
def test_price_table(model: str, price: cost.Price) -> None:
    assert cost.price_for(model) == price


def test_a_model_without_a_price_is_refused() -> None:
    with pytest.raises(cost.UnknownModelError, match="deepseek-v9"):
        cost.price_for("deepseek-v9")


def test_reserve_charges_up_front_and_refuses_a_reached_cap() -> None:
    cap = cost.SpendCap(0.01)

    cap.reserve(0.01)

    assert cap.spent_usd == pytest.approx(0.01)
    with pytest.raises(cost.BudgetExceededError):
        cap.reserve(0.01)
    assert cap.spent_usd == pytest.approx(0.01)
