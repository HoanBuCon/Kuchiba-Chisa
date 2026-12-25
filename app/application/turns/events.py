"""The typed events of a turn and the stream that hands them to the client (ADV-001)."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Iterator, Sequence
from datetime import datetime
from typing import Any

from app.application.turns.contracts import TurnEvent, TurnRequest
from app.domain.interfaces.agent_runtime import PLANNER_STEP, AgentProgress
from app.domain.interfaces.observability import SpanHandle, TelemetryDimensions
from app.domain.models.evidence import Evidence
from app.domain.models.thread import DowngradeReason, ModeDecision, Thread
from app.domain.services.chisa_voice import (
    AGENT_DEFAULT_LABEL,
    AGENT_PLANNING_LABEL,
    AGENT_TOOL_LABELS,
    AGENTIC_BUSY_NOTICE,
    AGENTIC_CHANNEL_CAPPED_NOTICE,
    AGENTIC_NOT_ENTITLED_NOTICE,
    AGENTIC_ROLE_REVOKED_NOTICE,
    EVIDENCE_UNTITLED,
)
from app.domain.services.knowledge.composer import tier_label
from app.domain.services.knowledge.lane_router import Lane

EVENT_STARTED = "turn.started"
EVENT_STEP = "agent.step"
EVENT_INTERRUPT = "interrupt"
EVENT_EVIDENCE = "evidence.added"
EVENT_TOKEN = "token"
EVENT_COMPLETED = "turn.completed"
EVENT_FAILED = "turn.failed"
STATUS_INPUT_BLOCKED = "input_blocked"
STATUS_BOUNDARY_REFUSED = "boundary_refused"
STATUS_INTERRUPTED = "interrupted"
STATUS_MEMORY_CONSENT_REQUIRED = "memory_consent_required"
# A refusal completes the turn without an error, so its span is degraded, not a bare "ok".
REFUSAL_STATUSES = frozenset(
    {STATUS_INPUT_BLOCKED, STATUS_MEMORY_CONSENT_REQUIRED, STATUS_BOUNDARY_REFUSED}
)
LORE_KIND = "lore"
_DOWNGRADE_NOTICES = {
    DowngradeReason.NOT_ENTITLED: AGENTIC_NOT_ENTITLED_NOTICE,
    DowngradeReason.ROLE_REVOKED: AGENTIC_ROLE_REVOKED_NOTICE,
    DowngradeReason.CHANNEL_CEILING: AGENTIC_CHANNEL_CAPPED_NOTICE,
    DowngradeReason.AGENTIC_BUSY: AGENTIC_BUSY_NOTICE,
}


class TurnStream:
    """Hands events from the turn task to the generator one at a time, like a plain yield."""

    def __init__(self) -> None:
        self._events: asyncio.Queue[TurnEvent | None] = asyncio.Queue()

    async def emit(self, event: TurnEvent) -> None:
        self._events.put_nowait(event)
        # Resumes only once the client took the event, so a slow client still paces the turn.
        await self._events.join()

    def close(self) -> None:
        self._events.put_nowait(None)

    async def drain(self) -> AsyncIterator[TurnEvent]:
        while (event := await self._events.get()) is not None:
            try:
                yield event
            finally:
                self._events.task_done()


def evidence_events(items: Sequence[Evidence]) -> Iterator[TurnEvent]:
    """Only lore is announced: memory and web items never leave as a title (STD-SEC-002)."""
    return (_evidence_event(item) for item in items if item.kind == LORE_KIND)


def _evidence_event(item: Evidence) -> TurnEvent:
    provenance = item.provenance
    url = provenance.source_id if _is_http_url(provenance.source_id) else None
    return TurnEvent(
        EVENT_EVIDENCE,
        {
            "evidence_id": item.evidence_id,
            "source_kind": provenance.source_type,
            "title": provenance.source_title or EVIDENCE_UNTITLED,
            "url": url,
            "tier": tier_label(item),
        },
    )


def _is_http_url(value: str) -> bool:
    return value.startswith(("http://", "https://"))


def step_event(step: AgentProgress) -> TurnEvent:
    """Only the step, a registry tool name and a fixed label leave; no prompt or arguments."""
    label = (
        AGENT_PLANNING_LABEL
        if step.tool == PLANNER_STEP
        else AGENT_TOOL_LABELS.get(step.tool, AGENT_DEFAULT_LABEL)
    )
    return TurnEvent(
        EVENT_STEP,
        {"step": step.step, "tool": step.tool, "status": step.status, "message": label},
    )


def advanced_step(payload: dict[str, Any]) -> TurnEvent:
    return TurnEvent(EVENT_STEP, payload)


def interrupt_event(prompt: str, expires_at: datetime) -> TurnEvent:
    return TurnEvent(
        EVENT_INTERRUPT,
        {"prompt": prompt, "options": [], "expires_at": expires_at.isoformat()},
    )


def annotate_turn(span: SpanHandle, event: TurnEvent) -> None:
    """Mode and lane are known once the turn starts; the outcome once it completes."""
    if event.type == EVENT_STARTED:
        span.set_dimensions(
            TelemetryDimensions(mode=event.data["mode_effective"], lane=event.data["lane"])
        )
    elif event.type == EVENT_COMPLETED:
        span.set_status("degraded" if event.data["status"] in REFUSAL_STATUSES else "ok")


def started_event(
    request: TurnRequest, thread: Thread, decision: ModeDecision, lane: Lane
) -> TurnEvent:
    reason = decision.downgrade_reason
    return TurnEvent(
        EVENT_STARTED,
        {
            "turn_id": str(request.turn_id),
            "thread_id": str(thread.id),
            "mode_effective": decision.effective.value,
            "lane": lane.value,
            "downgrade_reason": reason.value if reason else None,
            "notice": _DOWNGRADE_NOTICES.get(reason) if reason else None,
        },
    )
