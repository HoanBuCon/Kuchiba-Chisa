"""The thread so far, as one turn sees it (CONV-002)."""

from __future__ import annotations

from dataclasses import dataclass

from app.application.turn_appraisal import TurnLabelling
from app.domain.models.thread import ThreadSummary, TurnRecord


@dataclass(frozen=True)
class Conversation:
    """The thread so far: turns the summary lacks, the part of them that fits, and the summary."""

    uncovered: list[TurnRecord]
    uncovered_tokens: int
    history: list[TurnRecord]
    summary: ThreadSummary | None
    # The message's label in flight, when the turn appraises before it replies (EMO-002).
    labelling: TurnLabelling | None = None
