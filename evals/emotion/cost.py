"""Price estimate and spend cap for paid emotion runs (RESONA v2 §5.4)."""

from __future__ import annotations

from dataclasses import dataclass

from app.domain.interfaces.llm_provider import LLMResponse, StructuredPrompt
from app.shared.utils.token_estimator import TokenEstimator

DEFAULT_MAX_USD = 25.0
TOKENS_PER_MILLION = 1_000_000
# Typical reply length in tokens, measured on the companion prompt; used only before a run.
LABEL_OUTPUT_TOKENS = 150
# The separate labeller answers `{"user_act": ..., "strength": ...}` and nothing else.
CLASSIFIER_OUTPUT_TOKENS = 25
COMPOSER_OUTPUT_TOKENS = 200
JUDGE_OUTPUT_TOKENS = 150


@dataclass(frozen=True)
class Price:
    """USD per million tokens at peak hours, the dearest published rate."""

    cached_input: float
    input: float
    output: float


FLASH_PRICE = Price(cached_input=0.006, input=0.30, output=1.20)
PRO_PRICE = Price(cached_input=0.044, input=1.32, output=3.96)


class BudgetExceededError(RuntimeError):
    """The estimate or the running spend is above the owner's cap."""


def price_for(model: str) -> Price:
    return PRO_PRICE if "pro" in model.lower() else FLASH_PRICE


def usage_cost_usd(price: Price, response: LLMResponse) -> float:
    fresh = max(0, response.input_tokens - response.cached_input_tokens)
    return (
        fresh * price.input
        + response.cached_input_tokens * price.cached_input
        + response.output_tokens * price.output
    ) / TOKENS_PER_MILLION


def worst_case_usd(price: Price, calls: int, input_tokens: int, output_tokens: int) -> float:
    """Upper bound: every input token is a cache miss."""
    return calls * (input_tokens * price.input + output_tokens * price.output) / TOKENS_PER_MILLION


def prompt_tokens(prompt: StructuredPrompt) -> int:
    history = sum(TokenEstimator.estimate(turn["content"]) for turn in prompt.history)
    return (
        TokenEstimator.estimate(prompt.system)
        + TokenEstimator.estimate(prompt.user_message)
        + (history)
    )


def require_within_cap(estimate_usd: float, max_usd: float) -> None:
    if estimate_usd > max_usd:
        raise BudgetExceededError(
            f"estimated worst-case cost {estimate_usd:.2f} USD is above the cap {max_usd:.2f} USD"
        )


class BudgetTracker:
    """Adds up the real spend of a run and stops it before the cap is passed."""

    def __init__(self, max_usd: float) -> None:
        self.max_usd = max_usd
        self.spent_usd = 0.0

    def charge(self, price: Price, response: LLMResponse) -> None:
        self.spent_usd += usage_cost_usd(price, response)

    def ensure_room(self) -> None:
        if self.spent_usd >= self.max_usd:
            raise BudgetExceededError(
                f"spent {self.spent_usd:.2f} USD, the cap {self.max_usd:.2f} USD is reached"
            )


# Measured on the paid runs: the provider serves about four fifths of the input from its cache.
CACHE_RATIO = 0.2


def expected_usd(worst_case: float) -> float:
    """An estimate, not a bound: the worst case scaled by the measured cache ratio."""
    return worst_case * CACHE_RATIO
