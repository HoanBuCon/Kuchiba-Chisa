"""Configurable Agentic budget (AGT-006)."""

from __future__ import annotations

from dataclasses import dataclass

from app.domain.interfaces.llm_provider import LLMCallBudget
from app.domain.services.knowledge.lane_router import Lane
from app.domain.services.token_cost import TokenPrices

FINISH_TOOL = "finish"
ASK_TOOL = "ask_user"


@dataclass(frozen=True)
class AgentLimits:
    # Counts the planner's calls and the Composer's one, so a turn never exceeds it.
    max_llm_calls: int = 6
    max_tool_calls: int = 8
    deadline_seconds: float = 30.0
    max_planner_tokens: int = 30_000
    # Hard cap on the estimated spend of one turn (COST-002); prices come from the composition root.
    max_cost_usd: float = 0.01
    prices: TokenPrices = TokenPrices()
    max_results_per_call: int = 6
    max_result_chars: int = 320
    # Left for the Composer when the clock decides that the planner must stop.
    composer_reserve_seconds: float = 8.0

    def __post_init__(self) -> None:
        if self.max_llm_calls < 2:
            raise ValueError("the agent needs one planner call and one Composer call")
        if self.max_tool_calls < 1 or self.deadline_seconds <= self.composer_reserve_seconds:
            raise ValueError("the agent needs a tool call and time beyond the Composer reserve")
        if self.max_cost_usd <= 0:
            raise ValueError("the cost cap must be positive")

    @property
    def planner_calls(self) -> int:
        return self.max_llm_calls - 1

    def new_budget(self) -> LLMCallBudget:
        budget = LLMCallBudget.with_deadline(
            max_calls=self.max_llm_calls, timeout_seconds=self.deadline_seconds
        )
        budget.lane = Lane.AGENTIC.value
        return budget
