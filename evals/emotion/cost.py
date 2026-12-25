"""Defaults and token assumptions of the paid emotion runs (RESONA v2 §5.4)."""

from __future__ import annotations

from evals.cost import (
    CACHE_RATIO,
    FLASH_PRICE,
    PRO_PRICE,
    BudgetExceededError,
    BudgetTracker,
    Price,
    expected_usd,
    price_for,
    prompt_tokens,
    require_within_cap,
    usage_cost_usd,
)
from evals.cost import estimate as worst_case_usd

DEFAULT_MAX_USD = 25.0
# Typical reply length in tokens, measured on the companion prompt; used only before a run.
LABEL_OUTPUT_TOKENS = 150
# The separate labeller answers `{"user_act": ..., "strength": ...}` and nothing else.
CLASSIFIER_OUTPUT_TOKENS = 25
COMPOSER_OUTPUT_TOKENS = 200
JUDGE_OUTPUT_TOKENS = 150

__all__ = [
    "CACHE_RATIO",
    "CLASSIFIER_OUTPUT_TOKENS",
    "COMPOSER_OUTPUT_TOKENS",
    "DEFAULT_MAX_USD",
    "FLASH_PRICE",
    "JUDGE_OUTPUT_TOKENS",
    "LABEL_OUTPUT_TOKENS",
    "PRO_PRICE",
    "BudgetExceededError",
    "BudgetTracker",
    "Price",
    "expected_usd",
    "price_for",
    "prompt_tokens",
    "require_within_cap",
    "usage_cost_usd",
    "worst_case_usd",
]
