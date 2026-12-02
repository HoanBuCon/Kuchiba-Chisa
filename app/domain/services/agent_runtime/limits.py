"""Configurable Agentic budget (AGT-006)."""

from __future__ import annotations

from dataclasses import dataclass

from app.domain.interfaces.llm_provider import LLMCallBudget

FINISH_TOOL = "finish"


@dataclass(frozen=True)
class AgentLimits:
    # Counts the planner's calls and the Composer's one, so a turn never exceeds it.
    max_llm_calls: int = 6
    max_tool_calls: int = 8
    deadline_seconds: float = 30.0
    max_planner_tokens: int = 30_000
    max_results_per_call: int = 6
    max_result_chars: int = 320
    # Left for the Composer when the clock decides that the planner must stop.
    composer_reserve_seconds: float = 8.0

    def __post_init__(self) -> None:
        if self.max_llm_calls < 2:
            raise ValueError("the agent needs one planner call and one Composer call")
        if self.max_tool_calls < 1 or self.deadline_seconds <= self.composer_reserve_seconds:
            raise ValueError("the agent needs a tool call and time beyond the Composer reserve")

    @property
    def planner_calls(self) -> int:
        return self.max_llm_calls - 1

    def new_budget(self) -> LLMCallBudget:
        return LLMCallBudget.with_deadline(
            max_calls=self.max_llm_calls, timeout_seconds=self.deadline_seconds
        )
