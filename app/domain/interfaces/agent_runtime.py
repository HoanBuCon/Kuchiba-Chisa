"""Port of the Agentic lane: collect evidence with tools, hand it to the Composer (AGT-004)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from app.domain.interfaces.llm_provider import LLMCallBudget
from app.domain.models.evidence import Evidence
from app.domain.services.agent_tools.ledger import LedgerEntry


class AgentStopReason(StrEnum):
    SUFFICIENT = "sufficient"
    FINISHED = "finished"
    NO_ACTION = "no_action"
    PLANNER_FAILED = "planner_failed"
    BUDGET_LLM_CALLS = "budget_llm_calls"
    BUDGET_TOOL_CALLS = "budget_tool_calls"
    BUDGET_TIME = "budget_time"
    BUDGET_TOKENS = "budget_tokens"

    @property
    def budget_exhausted(self) -> bool:
        return self.value.startswith("budget_")


@dataclass(frozen=True)
class AgentRun:
    """What the loop found; the answer is written elsewhere, from `evidence` alone."""

    entries: tuple[LedgerEntry, ...]
    stop_reason: AgentStopReason
    planner_calls: int
    tool_calls: int

    @property
    def evidence(self) -> tuple[Evidence, ...]:
        return tuple(entry.evidence for entry in self.entries)


class IAgentRuntime(Protocol):
    async def run(self, question: str, budget: LLMCallBudget) -> AgentRun: ...
