"""Worst-case estimate of an Agentic run; estimating calls no LLM (COST-002)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from evals.cost import FLASH_PRICE, SpendCap, estimate
from evals.cost import require_within_cap as require_usd_within_cap
from evals.dataset import GoldenCase
from evals.gates import AGENTIC_TURN_COST_CEILING_USD

DEFAULT_MAX_USD = 1.0
# A judged answer carries a few corpus quotes of at most MAX_QUOTE_CHARS each.
JUDGE_INPUT_TOKENS = 8000
# Equals evals.judge.MAX_TOKENS; a test keeps them equal, so estimating never imports app settings.
JUDGE_OUTPUT_TOKENS = 1500
JUDGE_CASE_USD = estimate(FLASH_PRICE, 1, JUDGE_INPUT_TOKENS, JUDGE_OUTPUT_TOKENS)


@dataclass(frozen=True)
class RunEstimate:
    turns: int
    agentic_usd: float
    baseline_usd: float
    judge_usd: float

    @property
    def worst_case_usd(self) -> float:
        return self.agentic_usd + self.baseline_usd + self.judge_usd


def turns_in(cases: Sequence[GoldenCase]) -> int:
    return sum(len(case.turns) for case in cases)


def case_worst_usd(case: GoldenCase, per_turn_usd: float) -> float:
    return len(case.turns) * per_turn_usd


def estimate_run(cases: Sequence[GoldenCase], *, baseline: bool, judge: bool) -> RunEstimate:
    turns = turns_in(cases)
    return RunEstimate(
        turns=turns,
        agentic_usd=turns * AGENTIC_TURN_COST_CEILING_USD,
        # Advanced has a cost target, not a ceiling, so its worst case borrows the Agentic one.
        baseline_usd=turns * AGENTIC_TURN_COST_CEILING_USD if baseline else 0.0,
        judge_usd=len(cases) * JUDGE_CASE_USD if judge else 0.0,
    )


def require_within_cap(run: RunEstimate, max_usd: float) -> None:
    require_usd_within_cap(run.worst_case_usd, max_usd, label="worst-case cost", decimals=4)


__all__ = [
    "DEFAULT_MAX_USD",
    "JUDGE_CASE_USD",
    "JUDGE_INPUT_TOKENS",
    "JUDGE_OUTPUT_TOKENS",
    "RunEstimate",
    "SpendCap",
    "case_worst_usd",
    "estimate_run",
    "require_within_cap",
    "turns_in",
]
