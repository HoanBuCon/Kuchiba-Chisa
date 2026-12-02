"""Per-process concurrency limit of Agentic turns, apart from Advanced and companion (AGT-012)."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from uuid import uuid4

from app.domain.interfaces.agent_runtime import IGlobalAgentSlots
from app.domain.interfaces.observability import (
    CounterSignal,
    GaugeSignal,
    IOperationalTelemetry,
    NoopOperationalTelemetry,
    TelemetryDimensions,
)

log = logging.getLogger(__name__)
OUTCOME_GLOBAL = "global"
# Longer than the deadline ceiling of a turn, so a live turn never loses its lease.
GLOBAL_LEASE_TTL_SECONDS = 180


@dataclass(frozen=True)
class BulkheadLease:
    """A held process slot, plus the global lease when the global limit is on."""

    global_lease_id: str | None = None


class AgentBulkhead:
    """Never waits: a full bulkhead sends the turn to Advanced instead of queueing it."""

    def __init__(
        self,
        limit: int,
        telemetry: IOperationalTelemetry | None = None,
        global_slots: IGlobalAgentSlots | None = None,
        global_limit: int = 0,
    ) -> None:
        if limit < 1:
            raise ValueError("the Agentic bulkhead needs at least one slot")
        self._limit = limit
        self._global_slots = global_slots if global_limit > 0 else None
        self._global_limit = global_limit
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

    async def acquire(self) -> BulkheadLease | None:
        """The process slot first; the global one only when this process granted a slot."""
        if not self.try_acquire():
            return None
        if self._global_slots is None:
            return BulkheadLease()
        lease_id = uuid4().hex
        try:
            granted = await self._global_slots.try_acquire(
                lease_id, self._global_limit, GLOBAL_LEASE_TTL_SECONDS
            )
        except Exception:
            # Chat must not depend on Redis: fall back to the process limit alone.
            log.warning("global agent bulkhead unavailable, using the process limit only")
            return BulkheadLease()
        if not granted:
            self.release()
            self._telemetry.count(
                CounterSignal.AGENT_BULKHEAD_REJECTIONS, TelemetryDimensions(outcome=OUTCOME_GLOBAL)
            )
            return None
        return BulkheadLease(lease_id)

    async def release_lease(self, lease: BulkheadLease) -> None:
        self.release()
        if lease.global_lease_id is None or self._global_slots is None:
            return
        try:
            await self._global_slots.release(lease.global_lease_id)
        except Exception:
            # The lease expires on its own TTL, so a failed release only delays the slot.
            log.warning("global agent bulkhead release failed, the lease will expire")

    def release(self) -> None:
        self._in_use = max(0, self._in_use - 1)
        self._publish()

    def _publish(self) -> None:
        self._telemetry.set_gauge(
            GaugeSignal.AGENT_BULKHEAD_IN_USE, self._in_use, TelemetryDimensions()
        )
