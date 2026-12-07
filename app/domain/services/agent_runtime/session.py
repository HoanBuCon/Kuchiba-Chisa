"""State and decisions of one Agentic turn; the graph only decides the order of the steps."""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from pydantic import ValidationError

from app.domain.ingestion.entity_linking import fold_for_matching
from app.domain.interfaces.agent_runtime import (
    PLANNER_STEP,
    STATUS_DONE,
    STATUS_RUNNING,
    AgentCheckpoint,
    AgentProgress,
    AgentRun,
    AgentStopReason,
    ProgressSink,
    StepArguments,
)
from app.domain.interfaces.llm_provider import LLMCallBudget, LLMError, ToolCall
from app.domain.services.agent_runtime.limits import ASK_TOOL, FINISH_TOOL, AgentLimits
from app.domain.services.agent_runtime.planner import (
    ASK_SPEC,
    FINISH_SPEC,
    AgentPlanner,
    AskUserArguments,
    FinishArguments,
)
from app.domain.services.agent_runtime.scratchpad import (
    render_error,
    render_interrupt_exchange,
    render_results,
    render_scratchpad,
    restore_observations,
)
from app.domain.services.agent_tools.ledger import EvidenceLedger, LedgerEntry
from app.domain.services.agent_tools.registry import ToolError, ToolRegistry, ToolResult
from app.domain.services.token_cost import estimate_cost_usd

log = logging.getLogger(__name__)
_WHITESPACE = re.compile(r"\s+")
# Never below this, so a nearly spent clock still lets the tools that were started finish.
MIN_TOOL_WINDOW_SECONDS = 0.1


class EntityCoverage:
    """Deterministic sufficiency: every known entity of the question appears in the evidence."""

    def __init__(self, question: str, link: Callable[[str], Sequence[str]]) -> None:
        self._required = tuple(fold_for_matching(name) for name in link(question))

    def is_sufficient(self, entries: Sequence[LedgerEntry]) -> bool:
        if not entries:
            return False
        text = fold_for_matching(
            " ".join(f"{entry.source} {entry.evidence.text}" for entry in entries)
        )
        return all(name in text for name in self._required)


class AgentSession:
    def __init__(
        self,
        question: str,
        registry: ToolRegistry,
        planner: AgentPlanner,
        limits: AgentLimits,
        budget: LLMCallBudget,
        coverage: EntityCoverage,
        progress: ProgressSink | None = None,
        *,
        resume: AgentCheckpoint | None = None,
        reply: str = "",
        can_ask: bool = False,
    ) -> None:
        self._progress = progress
        self._question = question
        self._registry = registry
        self._planner = planner
        self._limits = limits
        self._budget = budget
        self._coverage = coverage
        self._ledger = EvidenceLedger()
        self._observations: list[str] = []
        self._arguments: dict[tuple[int, str], dict[str, Any]] = {}
        # One question per turn: after a resume the planner may not ask again, so it cannot loop.
        self._can_ask = can_ask and resume is None
        self._asked = ""
        self._pending: list[ToolCall] = []
        self._proposed: tuple[ToolCall, ...] = ()
        self._last_call = False
        self._ask_offered = False
        self._selected: tuple[str, ...] = ()
        self._step = 0
        self.planner_calls = 0
        self.tool_calls = 0
        self.stop: AgentStopReason | None = None
        self._carried_planner_calls = 0
        if resume is not None:
            self._restore(resume, reply)

    def _restore(self, checkpoint: AgentCheckpoint, reply: str) -> None:
        self._question = checkpoint.question
        for entry in checkpoint.entries:
            self._ledger.record(entry.tool, entry.step, (entry.evidence,))
        self._arguments = {(a.step, a.tool): a.arguments for a in checkpoint.arguments}
        self._observations = restore_observations(
            checkpoint.entries, self._limits, self._arguments
        )
        self._observations.append(render_interrupt_exchange(checkpoint.ask, reply))
        self._step = checkpoint.step
        self.planner_calls = self._carried_planner_calls = checkpoint.planner_calls
        self.tool_calls = checkpoint.tool_calls

    @property
    def pending(self) -> bool:
        return bool(self._pending)

    def result(self) -> AgentRun:
        entries = self._ledger.entries()
        if self._selected:
            entries = tuple(e for e in entries if e.evidence_id in self._selected)
        reason = self.stop or AgentStopReason.NO_ACTION
        checkpoint = self._checkpoint() if reason is AgentStopReason.INTERRUPTED else None
        return AgentRun(
            entries, reason, self.planner_calls, self.tool_calls, self._last_call, checkpoint
        )

    def _checkpoint(self) -> AgentCheckpoint:
        arguments = tuple(
            StepArguments(step, tool, args) for (step, tool), args in self._arguments.items()
        )
        return AgentCheckpoint(
            self._question,
            self._asked,
            self._ledger.entries(),
            self._step,
            self.planner_calls,
            self.tool_calls,
            arguments,
        )

    def _emit(self, tool: str, status: str) -> None:
        if self._progress is not None:
            self._progress(AgentProgress(self._step, tool, status))

    def _cost_stop(self) -> bool:
        """True when one more planner call, priced like the average so far, would pass the cap."""
        spent = estimate_cost_usd(
            self._limits.prices,
            self._budget.input_tokens,
            self._budget.cached_input_tokens,
            self._budget.output_tokens,
        )
        # Only this turn's calls were paid for; a resumed loop also counts the earlier ones.
        own_calls = self.planner_calls - self._carried_planner_calls
        average_call = spent / own_calls if own_calls else 0.0
        return spent + average_call > self._limits.max_cost_usd

    def _budget_stop(self) -> AgentStopReason | None:
        remaining = self._budget.remaining_seconds()
        if remaining is not None and remaining <= self._limits.composer_reserve_seconds:
            return AgentStopReason.BUDGET_TIME
        spent = self._budget.input_tokens + self._budget.output_tokens
        if spent >= self._limits.max_planner_tokens:
            return AgentStopReason.BUDGET_TOKENS
        if self._cost_stop():
            return AgentStopReason.BUDGET_COST
        if self.planner_calls >= self._limits.planner_calls:
            return AgentStopReason.BUDGET_LLM_CALLS
        return None

    async def plan(self) -> None:
        self.stop = self._budget_stop()
        if self.stop:
            return
        self._last_call = self.planner_calls + 1 >= self._limits.planner_calls
        # The last call can only finish, so a turn always ends with what was found.
        specs = (FINISH_SPEC,) if self._last_call else (*self._registry.specs(), FINISH_SPEC)
        self._ask_offered = self._can_ask and not self._last_call
        if self._ask_offered:
            specs = (*specs, ASK_SPEC)
        scratchpad = render_scratchpad(
            self._question,
            self._observations,
            planner_calls_left=self._limits.planner_calls - self.planner_calls,
            tool_calls_left=self._limits.max_tool_calls - self.tool_calls,
        )
        self.planner_calls += 1
        self._step += 1
        self._emit(PLANNER_STEP, STATUS_RUNNING)
        try:
            self._proposed = await self._planner.plan(scratchpad, specs, self._budget)
        except LLMError:
            log.warning("agent planner call failed")
            self.stop = AgentStopReason.PLANNER_FAILED

    def validate(self) -> None:
        """Allowlist, JSON Schema and budget checks; refusals go back to the planner (AGT-002)."""
        calls, last_call = self._proposed, self._last_call
        self._pending = []
        if not calls:
            self.stop = AgentStopReason.NO_ACTION
            return
        finish = next((call for call in calls if call.name == FINISH_TOOL), None)
        if finish is not None:
            self._finish(finish, last_call)
            return
        ask = next((call for call in calls if call.name == ASK_TOOL), None)
        if ask is not None and self._ask_offered:
            self._ask(ask)
            return
        for call in calls:
            self._accept_or_reject(call)

    def _finish(self, call: ToolCall, last_call: bool) -> None:
        try:
            ids = FinishArguments.model_validate(call.arguments or {}).evidence_ids
        except ValidationError:
            ids = []
        unknown = [i for i in ids if not self._ledger.is_citable(i)]
        if unknown and not last_call:
            self._observations.append(render_error(self._step, FINISH_TOOL, "unknown_evidence"))
            return
        self._selected = tuple(i for i in ids if self._ledger.is_citable(i))
        self.stop = AgentStopReason.FINISHED

    def _ask(self, call: ToolCall) -> None:
        try:
            arguments = AskUserArguments.model_validate(call.arguments or {})
        except ValidationError:
            self._reject(call, "invalid_arguments")
            return
        asked = _WHITESPACE.sub(" ", arguments.question).strip()
        if not asked:
            self._reject(call, "invalid_arguments")
            return
        self._asked = asked
        self.stop = AgentStopReason.INTERRUPTED

    def _accept_or_reject(self, call: ToolCall) -> None:
        if call.arguments is None:
            self._reject(call, "malformed")
        elif self.tool_calls + len(self._pending) >= self._limits.max_tool_calls:
            self._reject(call, "budget")
        elif error := self._registry.validate(call.name, call.arguments):
            self._reject(call, error.kind.value, error)
        else:
            self._pending.append(call)

    def _reject(self, call: ToolCall, kind: str, error: ToolError | None = None) -> None:
        self._observations.append(render_error(self._step, call.name, kind, error))

    async def act(self) -> None:
        calls, self._pending = self._pending, []
        self.tool_calls += len(calls)
        remaining = self._budget.remaining_seconds()
        window = (
            None
            if remaining is None
            else max(MIN_TOOL_WINDOW_SECONDS, remaining - self._limits.composer_reserve_seconds)
        )
        for call in calls:
            self._emit(call.name, STATUS_RUNNING)
        try:
            results = await asyncio.wait_for(
                asyncio.gather(
                    *(
                        self._registry.execute(
                            call.name, call.arguments or {}, step=self._step, ledger=self._ledger
                        )
                        for call in calls
                    )
                ),
                window,
            )
        except TimeoutError:
            self.stop = AgentStopReason.BUDGET_TIME
            return
        for call, result in zip(calls, results, strict=True):
            self._observe(result, call.arguments)
            self._emit(result.tool, STATUS_DONE)

    def _observe(self, result: ToolResult, arguments: Mapping[str, Any] | None) -> None:
        if result.error is not None:
            block = render_error(self._step, result.tool, result.error.kind.value, result.error)
        else:
            if arguments:
                self._arguments[(self._step, result.tool)] = dict(arguments)
            block = render_results(
                self._step, result.tool, result.entries, self._limits, arguments
            )
        self._observations.append(block)

    def check(self) -> None:
        """Stop when the evidence is enough or the tools are spent; otherwise plan again."""
        if self.stop:
            return
        if self._coverage.is_sufficient(self._ledger.entries()):
            self.stop = AgentStopReason.SUFFICIENT
        elif self.tool_calls >= self._limits.max_tool_calls:
            self.stop = AgentStopReason.BUDGET_TOOL_CALLS
