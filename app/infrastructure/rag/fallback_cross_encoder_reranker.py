"""Primary reranker with a lazily built local fallback and a dead-key cooldown."""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from time import monotonic

from app.domain.interfaces.observability import (
    CounterSignal,
    IOperationalTelemetry,
    NoopOperationalTelemetry,
    TelemetryDimensions,
)
from app.domain.interfaces.reranker import (
    ICrossEncoderReranker,
    RerankerDataBoundary,
    RerankerFailureKind,
    RerankerUnavailableError,
)

logger = logging.getLogger(__name__)

# A spent balance or rejected key does not heal within a turn, so stop calling it.
PRIMARY_COOLDOWN_SECONDS = 300.0
_COOLDOWN_FAILURES = frozenset({RerankerFailureKind.BILLING, RerankerFailureKind.AUTH})


class FallbackCrossEncoderReranker:
    """Try the primary, then the fallback; raise only when both are unusable."""

    def __init__(
        self,
        *,
        primary: ICrossEncoderReranker,
        fallback_factory: Callable[[], ICrossEncoderReranker | None],
        telemetry: IOperationalTelemetry | None = None,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        self._primary = primary
        self._fallback_factory = fallback_factory
        self._telemetry = telemetry or NoopOperationalTelemetry()
        self._clock = clock
        self._fallback: ICrossEncoderReranker | None = None
        self._fallback_built = False
        self._primary_skipped_until = 0.0

    @property
    def data_boundary(self) -> RerankerDataBoundary:
        # Stay as strict as the primary: evidence policy is decided before either runs.
        return self._primary.data_boundary

    @property
    def provider_name(self) -> str:
        return self._primary.provider_name

    async def rerank(self, query: str, documents: Sequence[str]) -> list[float]:
        primary_error: RerankerUnavailableError | None = None
        if self._clock() >= self._primary_skipped_until:
            try:
                scores = await self._primary.rerank(query, documents)
            except (RerankerUnavailableError, TimeoutError) as error:
                primary_error = self._as_unavailable(error)
                self._start_cooldown_if_dead(primary_error)
            else:
                self._record("primary")
                return scores
        fallback = self._get_fallback()
        if fallback is not None:
            try:
                scores = await fallback.rerank(query, documents)
            except (RerankerUnavailableError, TimeoutError):
                logger.warning("Fallback reranker failed; keeping fused order")
            else:
                self._record("fallback")
                return scores
        self._record("fused")
        raise primary_error or RerankerUnavailableError("all rerankers are unavailable")

    @staticmethod
    def _as_unavailable(error: Exception) -> RerankerUnavailableError:
        if isinstance(error, RerankerUnavailableError):
            return error
        return RerankerUnavailableError(
            "reranker timed out", failure_kind=RerankerFailureKind.TIMEOUT
        )

    def _start_cooldown_if_dead(self, error: RerankerUnavailableError) -> None:
        if error.failure_kind in _COOLDOWN_FAILURES:
            self._primary_skipped_until = self._clock() + PRIMARY_COOLDOWN_SECONDS

    def _get_fallback(self) -> ICrossEncoderReranker | None:
        if not self._fallback_built:
            self._fallback = self._fallback_factory()
            self._fallback_built = True
        return self._fallback

    def _record(self, served_by: str) -> None:
        self._telemetry.count(
            CounterSignal.RERANKER_SERVED,
            TelemetryDimensions(stage="reranker_total", outcome=served_by),
        )
