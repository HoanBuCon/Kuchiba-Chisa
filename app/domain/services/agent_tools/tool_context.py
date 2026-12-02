"""Per-call context for tools that need the turn's ledger or memory owner (AGT-004, MEM-007)."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

from app.domain.services.agent_tools.ledger import EvidenceLedger


@dataclass(frozen=True)
class TurnScope:
    """Who the turn belongs to; `memory_owner` is already guild-scoped for Discord bots."""

    memory_owner: str
    is_guest: bool
    # Set by the turn when the question is about the game world; web tools refuse then (KNW-008).
    lore_question: bool = False


@dataclass(frozen=True)
class ToolContext:
    ledger: EvidenceLedger
    scope: TurnScope | None


# Context variables keep the planner-facing tool signature unchanged, so the planner can never
# pass an owner or a ledger of its own.
_turn_scope: ContextVar[TurnScope | None] = ContextVar("agent_turn_scope", default=None)
_tool_context: ContextVar[ToolContext | None] = ContextVar("agent_tool_context", default=None)


@contextmanager
def bind_turn_scope(scope: TurnScope) -> Iterator[None]:
    token = _turn_scope.set(scope)
    try:
        yield
    finally:
        _turn_scope.reset(token)


@contextmanager
def bind_tool_context(ledger: EvidenceLedger) -> Iterator[None]:
    token = _tool_context.set(ToolContext(ledger, _turn_scope.get()))
    try:
        yield
    finally:
        _tool_context.reset(token)


def current_tool_context() -> ToolContext:
    context = _tool_context.get()
    if context is None:
        raise LookupError("tool context is only available while the registry runs a tool")
    return context
