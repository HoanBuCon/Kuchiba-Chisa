"""Per-process concurrency limit of Agentic turns, apart from Advanced and companion (AGT-012)."""

from __future__ import annotations

from app.domain.interfaces.observability import (
    CounterSignal,
    GaugeSignal,
    IOperationalTelemetry,
    NoopOperationalTelemetry,
    TelemetryDimensions,
)


class AgentBulkhead:
    """Never waits: a full bulkhead sends the turn to Advanced instead of queueing it."""

    def __init__(self, limit: int, telemetry: IOperationalTelemetry | None = None) -> None:
        if limit < 1:
            raise ValueError("the Agentic bulkhead needs at least one slot")
        self._limit = limit
        self._in_use = 0
        self._telemetry = telemetry or NoopOperationalTelemetry()

    def try_acquire(self) -> bool:
        # No await between the check and the increment, so two turns cannot take the last slot.
        if self._in_use >= self._limit:
            self._telemetry.count(CounterSignal.AGENT_BULKHEAD_REJECTIONS, TelemetryDimensions())
            return False
        self._in_use += 1
        self._publish()
        return True

    def release(self) -> None:
        self._in_use = max(0, self._in_use - 1)
        self._publish()

    def _publish(self) -> None:
        self._telemetry.set_gauge(
            GaugeSignal.AGENT_BULKHEAD_IN_USE, self._in_use, TelemetryDimensions()
        )
