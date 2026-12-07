"""Port of the Agentic lane: collect evidence with tools, hand it to the Composer (AGT-004)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol
from uuid import UUID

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
    BUDGET_COST = "budget_cost"
    # The planner asked the user a question; the turn is saved and resumes on the reply (AGT-008).
    INTERRUPTED = "interrupted"

    @property
    def budget_exhausted(self) -> bool:
        return self.value.startswith("budget_")


@dataclass(frozen=True)
class AgentProgress:
    """One typed step of a running turn, with no prompt, argument or evidence text (AGT-009)."""

    step: int
    tool: str
    status: str


PLANNER_STEP = "plan"
STATUS_RUNNING = "running"
STATUS_DONE = "done"
ProgressSink = Callable[[AgentProgress], None]


@dataclass(frozen=True)
class StepArguments:
    """The arguments a tool was called with in one step, so a restored scratchpad can show them."""

    step: int
    tool: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class AgentCheckpoint:
    """What a paused loop needs to continue: the question asked, the ledger and the counters."""

    question: str
    ask: str
    entries: tuple[LedgerEntry, ...]
    step: int
    planner_calls: int
    tool_calls: int
    arguments: tuple[StepArguments, ...] = ()


@dataclass(frozen=True)
class AgentRun:
    """What the loop found; the answer is written elsewhere, from `evidence` alone."""

    entries: tuple[LedgerEntry, ...]
    stop_reason: AgentStopReason
    planner_calls: int
    tool_calls: int
    # The last planner call could only finish, so the loop was out of room to search.
    forced_finish: bool = False
    # Set only when the loop stopped as INTERRUPTED.
    checkpoint: AgentCheckpoint | None = None

    @property
    def evidence(self) -> tuple[Evidence, ...]:
        return tuple(entry.evidence for entry in self.entries)


class IAgentRuntime(Protocol):
    async def run(
        self,
        question: str,
        budget: LLMCallBudget,
        progress: ProgressSink | None = None,
        *,
        resume: AgentCheckpoint | None = None,
        can_ask: bool = False,
    ) -> AgentRun:
        """`question` is the user's message; with `resume` it is the reply to the checkpoint."""
        ...


class IAgentCheckpointStore(Protocol):
    """One pending interrupt per thread, gone after its time to live (AGT-008)."""

    async def put(self, thread_id: UUID, checkpoint: AgentCheckpoint, ttl_seconds: int) -> None: ...

    async def take(self, thread_id: UUID) -> AgentCheckpoint | None:
        """Reads and removes the checkpoint, so a reply resumes it once."""
        ...

    async def discard(self, thread_id: UUID) -> bool:
        """True when a checkpoint was waiting."""
        ...


class IGlobalAgentSlots(Protocol):
    """Agentic turns running across every process; a lease frees itself after its TTL (AGT-012)."""

    async def try_acquire(self, lease_id: str, limit: int, ttl_seconds: int) -> bool: ...

    async def release(self, lease_id: str) -> None: ...
