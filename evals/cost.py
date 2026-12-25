"""Prices, worst-case estimates and spend caps for every paid eval run (COST-002)."""

from __future__ import annotations

from dataclasses import dataclass

from app.domain.interfaces.llm_provider import LLMResponse, StructuredPrompt
from app.shared.utils.token_estimator import TokenEstimator

TOKENS_PER_MILLION = 1_000_000
# Measured on the paid runs: the provider serves about four fifths of the input from its cache.
CACHE_RATIO = 0.2


@dataclass(frozen=True)
class Price:
    """USD per million tokens at peak hours, the dearest published rate."""

    cached_input: float
    input: float
    output: float


FLASH_PRICE = Price(cached_input=0.006, input=0.30, output=1.20)
PRO_PRICE = Price(cached_input=0.044, input=1.32, output=3.96)
PRICES = {
    "deepseek-flash": FLASH_PRICE,
    "deepseek-v4-flash": FLASH_PRICE,
    "deepseek-v4-flash-vision-exp": FLASH_PRICE,
    "deepseek-v4-pro": PRO_PRICE,
}


class BudgetExceededError(RuntimeError):
    """The estimate or the running spend is above the owner's cap."""


class UnknownModelError(ValueError):
    """A model without a price cannot be capped, so no run may use it."""


def price_for(model: str) -> Price:
    price = PRICES.get(model.lower())
    if price is None:
        raise UnknownModelError(f"no price for model {model!r}; add it to evals.cost.PRICES")
    return price


def estimate(price: Price, calls: int, input_tokens: int, output_tokens: int) -> float:
    """Upper bound in USD: every input token is a cache miss."""
    return calls * (input_tokens * price.input + output_tokens * price.output) / TOKENS_PER_MILLION


def expected_usd(worst_case: float) -> float:
    """An estimate, not a bound: the worst case scaled by the measured cache ratio."""
    return worst_case * CACHE_RATIO


def usage_cost_usd(price: Price, response: LLMResponse) -> float:
    fresh = max(0, response.input_tokens - response.cached_input_tokens)
    return (
        fresh * price.input
        + response.cached_input_tokens * price.cached_input
        + response.output_tokens * price.output
    ) / TOKENS_PER_MILLION


def prompt_tokens(prompt: StructuredPrompt) -> int:
    history = sum(TokenEstimator.estimate(turn["content"]) for turn in prompt.history)
    return (
        TokenEstimator.estimate(prompt.system)
        + TokenEstimator.estimate(prompt.user_message)
        + history
    )


def require_within_cap(
    estimate_usd: float,
    max_usd: float,
    *,
    label: str = "estimated worst-case cost",
    decimals: int = 2,
) -> None:
    """Refuses to start a run; `label` and `decimals` keep each suite's wording."""
    if estimate_usd > max_usd:
        raise BudgetExceededError(
            f"{label} {estimate_usd:.{decimals}f} USD is above the cap {max_usd:.{decimals}f} USD"
        )


class SpendCap:
    """Adds up the spend of a run; a call whose price is unknown is charged its worst case."""

    def __init__(self, max_usd: float) -> None:
        self.max_usd = max_usd
        self.spent_usd = 0.0

    def charge(self, cost_usd: float | None, worst_case: float) -> None:
        self.spent_usd += worst_case if cost_usd is None else cost_usd

    def allows(self, next_worst_case: float) -> bool:
        """True when a call of that size still fits under the cap."""
        return self.spent_usd + next_worst_case <= self.max_usd

    def ensure_room(self) -> None:
        if self.spent_usd >= self.max_usd:
            raise BudgetExceededError(
                f"spent {self.spent_usd:.2f} USD, the cap {self.max_usd:.2f} USD is reached"
            )

    def reserve(self, worst_case: float) -> None:
        """Charges a call before it is sent; only a cap already reached refuses it."""
        self.ensure_room()
        self.charge(None, worst_case)


class BudgetTracker:
    """A cap fed by gateway responses, for runs that learn a call's cost from its usage."""

    def __init__(self, max_usd: float) -> None:
        self.cap = SpendCap(max_usd)

    @property
    def max_usd(self) -> float:
        return self.cap.max_usd

    @property
    def spent_usd(self) -> float:
        return self.cap.spent_usd

    def charge(self, price: Price, response: LLMResponse) -> None:
        cost_usd = usage_cost_usd(price, response)
        self.cap.charge(cost_usd, cost_usd)

    def ensure_room(self) -> None:
        self.cap.ensure_room()
