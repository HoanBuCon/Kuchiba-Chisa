"""Labels the act of a message beside the turn's other work, then previews its effect (EMO-002).

The label starts when the turn does and is awaited with a deadline just before the Composer, so
the prompt already shows how this message moved Chisa. The preview is in memory and never
persisted (EMO-009); the single commit still happens when the turn is stored (EMO-003).
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import replace
from time import monotonic
from typing import Any

from app.domain.interfaces.llm_provider import LLMCallBudget
from app.domain.interfaces.personal_context import PersonalContext
from app.domain.services.emotion_engine import EmotionEngine
from app.domain.services.emotion_labeller import (
    LABELLER_CALL,
    EmotionLabeller,
    LabelOutcome,
    previous_assistant_reply,
)
from app.domain.services.resona.acts import (
    LABEL_REASON_KEY,
    LABEL_SOURCE_KEY,
    REASON_FAILED,
    REASON_TIMEOUT,
    SOURCE_FALLBACK,
    SOURCE_LABELLER,
)
from app.domain.services.resona.turn_update import ResonaFlags, appraised_view


class TurnLabelling:
    """One turn's label in flight: previewed before the reply, committed when the turn is stored."""

    def __init__(
        self,
        task: asyncio.Task[LabelOutcome],
        deadline: float,
        engine: EmotionEngine,
        flags: ResonaFlags,
        message: str,
    ) -> None:
        self._task = task
        self._deadline = deadline
        self._engine = engine
        self._flags = flags
        self._message = message

    async def preview(self, loaded: PersonalContext) -> PersonalContext:
        """The context with the state this message leads to; untouched when no label arrived."""
        outcome = await self._within_deadline()
        if outcome is None or outcome.labels is None or loaded.stored_emotion is None:
            return loaded
        shown = appraised_view(
            self._engine,
            loaded.stored_emotion,
            outcome.labels,
            self._flags,
            message=self._message,
        )
        return replace(loaded, emotion=shown)

    def sentiment(self) -> Mapping[str, Any]:
        """The label to commit if it has arrived by now, else a marked no-change; never waits."""
        outcome = self._finished()
        if outcome is not None and outcome.labels is not None:
            return {**outcome.labels, LABEL_SOURCE_KEY: SOURCE_LABELLER}
        reason = outcome.reason if outcome is not None else REASON_TIMEOUT
        self.cancel()
        return {LABEL_SOURCE_KEY: SOURCE_FALLBACK, LABEL_REASON_KEY: reason}

    def cancel(self) -> None:
        """Stops the call when the turn is abandoned; harmless once it has finished."""
        self._task.cancel()

    async def _within_deadline(self) -> LabelOutcome | None:
        if not self._task.done():
            try:
                await asyncio.wait_for(
                    asyncio.shield(self._task), timeout=max(0.0, self._deadline - monotonic())
                )
            except TimeoutError:
                return None
            except asyncio.CancelledError:
                if not self._task.cancelled():
                    raise
        return self._finished()

    def _finished(self) -> LabelOutcome | None:
        if not self._task.done():
            return None
        if self._task.cancelled():
            return LabelOutcome(None, REASON_FAILED)
        return self._task.result()


class TurnAppraisal:
    """Starts a turn's label and carries what the preview needs; one per service."""

    def __init__(
        self,
        labeller: EmotionLabeller,
        engine: EmotionEngine,
        flags: ResonaFlags,
        wait_seconds: float,
    ) -> None:
        self._labeller = labeller
        self._engine = engine
        self._flags = flags
        self._wait = wait_seconds

    def begin(
        self, message: str, history: list[dict[str, str]], budget: LLMCallBudget
    ) -> TurnLabelling:
        """Grants the label its own call slot, so the reply never competes with it."""
        budget.grant_side_call(LABELLER_CALL)
        task = self._labeller.start(
            message, previous_assistant_reply(history), budget, budget.lane
        )
        return TurnLabelling(task, monotonic() + self._wait, self._engine, self._flags, message)
