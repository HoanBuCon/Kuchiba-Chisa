"""Safe paid runs: stop on fatal provider errors, retry transient ones (RESONA v2 §5.4)."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from app.application.llm_gateway import classify_llm_failure
from app.config.settings import settings
from app.domain.interfaces.llm_provider import (
    LLMCallBudget,
    LLMError,
    LLMFailureClass,
    LLMResponse,
    StructuredPrompt,
)
from evals.emotion.gateway import Generator

# Money, key or routing is wrong: every further call would fail the same way, so the run stops.
FATAL_FAILURES = frozenset(
    {
        LLMFailureClass.BILLING,
        LLMFailureClass.AUTH_CONFIG,
        LLMFailureClass.NO_COMPATIBLE_PROVIDER,
    }
)
# A bad reply (invalid JSON) is not retried: the schema error rate is itself a suite A metric.
TRANSIENT_FAILURES = frozenset(
    {
        LLMFailureClass.TIMEOUT,
        LLMFailureClass.RATE_LIMIT,
        LLMFailureClass.PROVIDER_5XX,
        LLMFailureClass.TRANSPORT,
        LLMFailureClass.CIRCUIT_OPEN,
        LLMFailureClass.DEADLINE_EXCEEDED,
        # The gateway's own concurrency gate said "busy": nothing reached the provider.
        LLMFailureClass.BULKHEAD_REJECTED,
    }
)
EXIT_FATAL = 4


class FatalProviderError(RuntimeError):
    """The provider refused for a reason retrying cannot fix; the whole run must stop."""


@dataclass(frozen=True)
class RetryPolicy:
    tries: int = 3
    backoff_seconds: float = 2.0
    breaker_recovery_seconds: float = 0.0


DEFAULT_RETRY = RetryPolicy(breaker_recovery_seconds=settings.LLM_BREAKER_RECOVERY_SECONDS + 1.0)


class StopSwitch:
    """Shared by every call of a run: once tripped, no further call is made."""

    def __init__(self) -> None:
        self.reason: str | None = None

    @property
    def tripped(self) -> bool:
        return self.reason is not None

    def trip(self, reason: str) -> None:
        if self.reason is None:
            self.reason = reason


def _with_fresh_budget(prompt: StructuredPrompt) -> StructuredPrompt:
    """Each attempt gets its own call budget, so a retry is never refused as an exhausted turn."""
    budget = LLMCallBudget(max_calls=prompt.call_budget.max_calls)
    return prompt.model_copy(update={"call_budget": budget})


class ResilientGenerator:
    """Wraps the gateway: bounded retries with backoff, and a fatal error halts everyone."""

    def __init__(self, inner: Generator, policy: RetryPolicy, switch: StopSwitch) -> None:
        self._inner = inner
        self._policy = policy
        self._switch = switch

    def _wait_before_retry(self, failure: LLMFailureClass, attempt: int) -> float:
        backoff = self._policy.backoff_seconds * 2 ** (attempt - 1)
        if failure is LLMFailureClass.CIRCUIT_OPEN:
            # An open breaker refuses every call until it recovers; retrying sooner is wasted.
            return max(backoff, self._policy.breaker_recovery_seconds)
        return backoff

    async def generate(self, prompt: StructuredPrompt) -> LLMResponse:
        attempt = 1
        while True:
            if self._switch.reason is not None:
                raise FatalProviderError(self._switch.reason)
            try:
                return await self._inner.generate(_with_fresh_budget(prompt))
            except LLMError as error:
                failure = classify_llm_failure(error)
                if failure in FATAL_FAILURES:
                    reason = f"{failure.value.upper()}: {error}"
                    self._switch.trip(reason)
                    raise FatalProviderError(reason) from error
                if failure not in TRANSIENT_FAILURES or attempt >= self._policy.tries:
                    raise
            await asyncio.sleep(self._wait_before_retry(failure, attempt))
            attempt += 1
