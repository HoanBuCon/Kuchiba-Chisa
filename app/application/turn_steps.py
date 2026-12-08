"""Progress steps of an Advanced turn: sequence, fixed label and counts, no content (MON-013)."""

from __future__ import annotations

from time import monotonic
from typing import Any

from app.domain.services.chisa_voice import ADVANCED_STEP_LABELS

STATUS_STARTED = "started"
STATUS_DONE = "done"
STATUS_SKIPPED = "skipped"

UNDERSTAND = "understand"
RETRIEVE = "retrieve"
CORRECTIVE = "corrective"
WEB = "web"
COMPOSE = "compose"
VERIFY = "verify"


class AdvancedSteps:
    """Numbers the steps of one turn and times each from its start to its done."""

    def __init__(self) -> None:
        self._numbers: dict[str, int] = {}
        self._started_at: dict[str, float] = {}

    def started(self, tool: str) -> dict[str, Any]:
        self._started_at[tool] = monotonic()
        return self._payload(tool, STATUS_STARTED)

    def done(self, tool: str, *, count: int | None = None) -> dict[str, Any]:
        started_at = self._started_at.pop(tool, None)
        elapsed = None if started_at is None else _milliseconds(monotonic() - started_at)
        return self._payload(tool, STATUS_DONE, count=count, elapsed_ms=elapsed)

    def done_after(self, tool: str, seconds: float) -> dict[str, Any]:
        """For a step that ran before the stream opened, so its duration is already known."""
        return self._payload(tool, STATUS_DONE, elapsed_ms=_milliseconds(seconds))

    def skipped(self, tool: str) -> dict[str, Any]:
        self._started_at.pop(tool, None)
        return self._payload(tool, STATUS_SKIPPED)

    def _payload(
        self,
        tool: str,
        status: str,
        *,
        count: int | None = None,
        elapsed_ms: int | None = None,
    ) -> dict[str, Any]:
        # One number per step, so a client updates its started row instead of adding one.
        number = self._numbers.setdefault(tool, len(self._numbers) + 1)
        payload: dict[str, Any] = {
            "step": number,
            "tool": tool,
            "status": status,
            "message": ADVANCED_STEP_LABELS[tool],
        }
        if count is not None:
            payload["count"] = count
        if elapsed_ms is not None:
            payload["elapsed_ms"] = elapsed_ms
        return payload


def _milliseconds(seconds: float) -> int:
    return round(seconds * 1000)
