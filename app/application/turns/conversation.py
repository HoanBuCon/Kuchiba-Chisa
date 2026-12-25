"""The thread so far, as one turn sees it (CONV-002)."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from app.application.turn_appraisal import TurnLabelling
from app.domain.interfaces.threads import IThreadStore, IThreadSummaryStore
from app.domain.models.thread import ThreadSummary, TurnRecord
from app.domain.services.conversation_window import (
    UNCOVERED_FETCH_LIMIT,
    TokenCounter,
    turn_tokens,
    window_turns,
)


@dataclass(frozen=True)
class Conversation:
    """The thread so far: turns the summary lacks, the part of them that fits, and the summary."""

    uncovered: list[TurnRecord]
    uncovered_tokens: int
    history: list[TurnRecord]
    summary: ThreadSummary | None
    # The message's label in flight, when the turn appraises before it replies (EMO-002).
    labelling: TurnLabelling | None = None


class ConversationLoader:
    def __init__(
        self,
        threads: IThreadStore,
        summaries: IThreadSummaryStore | None,
        history_token_budget: int,
        count_tokens: TokenCounter,
    ) -> None:
        self._threads = threads
        self._summaries = summaries
        self._history_budget = history_token_budget
        self._count_tokens = count_tokens

    async def load(self, thread_id: UUID) -> Conversation:
        summary = await self._summaries.get(thread_id) if self._summaries else None
        uncovered = await self._threads.recent_turns(
            thread_id,
            UNCOVERED_FETCH_LIMIT,
            after_turn=summary.covered_turn_id if summary else None,
        )
        # Counted once here: the window and the summary trigger both read these costs.
        costs = [turn_tokens(turn, self._count_tokens) for turn in uncovered]
        history = window_turns(uncovered, costs, self._history_budget)
        return Conversation(uncovered, sum(costs), history, summary)
