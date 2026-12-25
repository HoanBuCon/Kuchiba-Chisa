"""Spend cap of the paid eval CLIs (owner decision 2026-12-25, COST-002)."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from typing import TYPE_CHECKING

from app.domain.interfaces.llm_provider import LLMCallBudget, LLMResponse, StructuredPrompt
from app.shared.utils.token_estimator import TokenEstimator
from evals.cost import (
    BudgetExceededError,
    Price,
    SpendCap,
    UnknownModelError,
    estimate,
    price_for,
    prompt_tokens,
    require_within_cap,
    usage_cost_usd,
)
from evals.dataset import GoldenCase
from evals.gates import AGENTIC_TURN_COST_CEILING_USD

if TYPE_CHECKING:
    # evals.gateway needs app settings, which `python -m evals validate` must not require.
    from evals.gateway import Generator

DEFAULT_MAX_USD = 0.50
EXIT_OVER_CAP = 3


def add_cap_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--max-usd", type=float, default=DEFAULT_MAX_USD)
    parser.add_argument(
        "--estimate-only", action="store_true", help="print the worst case and stop"
    )


def call_ceiling_usd(prompt: StructuredPrompt, price: Price) -> float:
    """Every input token a cache miss, every allowed output token used."""
    schema_tokens = TokenEstimator.estimate(json.dumps(prompt.response_schema))
    output_tokens = prompt.max_tokens or 0
    return estimate(price, 1, prompt_tokens(prompt) + schema_tokens, output_tokens)


def within_cap(calls: int, worst_case_usd: float, max_usd: float) -> bool:
    """Prints the worst case before anything is sent; False when the run must not start."""
    sys.stdout.write(f"{calls} calls, worst case {worst_case_usd:.4f} USD, cap {max_usd:.2f} USD\n")
    try:
        require_within_cap(worst_case_usd, max_usd, label="worst-case cost", decimals=4)
    except BudgetExceededError as error:
        sys.stderr.write(f"Refused: {error}\n")
        return False
    return True


def turns_within_cap(turns: int, max_usd: float) -> bool:
    """A turn over HTTP reports no usage, so each one is charged the per-turn ceiling."""
    return within_cap(turns, turns * AGENTIC_TURN_COST_CEILING_USD, max_usd)


def check_run_cap(cases: Sequence[GoldenCase], args: argparse.Namespace) -> int | None:
    """The exit code that ends `evals run` before its first turn, or None to go on."""
    if not turns_within_cap(sum(len(case.turns) for case in cases), args.max_usd):
        return EXIT_OVER_CAP
    return 0 if args.estimate_only else None


class CappedGenerator:
    """A gateway that never sends a call whose ceiling does not fit under the cap."""

    def __init__(self, generator: Generator, price: Price, cap: SpendCap) -> None:
        self._generator = generator
        self._price = price
        self._cap = cap

    async def generate(self, prompt: StructuredPrompt) -> LLMResponse:
        ceiling = call_ceiling_usd(prompt, self._price)
        if not self._cap.allows(ceiling):
            raise BudgetExceededError(
                f"spent {self._cap.spent_usd:.4f} USD, the next call may pass "
                f"the cap {self._cap.max_usd:.2f} USD"
            )
        # A retried attempt may be billed unseen, so one request per charged ceiling.
        prompt.call_budget = LLMCallBudget(max_calls=1)
        response: LLMResponse | None = None
        try:
            response = await self._generator.generate(prompt)
            return response
        finally:
            self._cap.charge(_billed_usd(response), ceiling)


def _billed_usd(response: LLMResponse | None) -> float | None:
    """None when the cost is unknown: a failed call, no usage figures or an unpriced model."""
    if response is None or not response.input_tokens:
        return None
    try:
        return usage_cost_usd(price_for(response.model), response)
    except UnknownModelError:
        return None
