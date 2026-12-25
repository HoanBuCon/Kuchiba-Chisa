"""Bounded, content-free OpenTelemetry adapter."""

from __future__ import annotations

import threading
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import fields
from typing import Any
from uuid import UUID

from opentelemetry import metrics, trace
from opentelemetry.propagate import extract, inject
from opentelemetry.semconv._incubating.attributes import gen_ai_attributes as gen_ai
from opentelemetry.trace import Link, Status, StatusCode

from app.domain.interfaces.agent_runtime import AgentStopReason
from app.domain.interfaces.observability import (
    BudgetKind,
    CounterSignal,
    GaugeSignal,
    HistogramSignal,
    IOperationalTelemetry,
    NoopOperationalTelemetry,
    SpanHandle,
    TelemetryDimensions,
    TraceOperation,
)
from app.domain.observability.steps import (
    PipelineStep,
    StepKind,
    registered_agent_nodes,
    registered_step_names,
    registered_tool_names,
)
from app.domain.services.knowledge.context_packer import PackSection
from app.domain.services.knowledge.lane_router import Lane
from app.domain.services.sentiment_telemetry import (
    LABEL_SOURCES,
    LABEL_VALUES_BY_FIELD,
    NUMERIC_FIELDS,
)

_MAX_VALUES_PER_DIMENSION = 128
_ROUTES = frozenset(
    {
        "/health", "/ready", "/api/v1/chat", "/api/v1/chat/stream",
        "/api/v1/community/chat", "/api/v1/auth/other", "/api/v1/chat/other",
        "/api/v1/community/other", "/api/v1/admin/other", "/api/v2/chat/turns", "/api/v2/me/memory",
        "/api/v2/me/exports", "/api/v2/me/account/deletion", "/api/v2/other",
        "/assets/*", "/static/*", "other",
    }
)
_STAGES = frozenset(
    {
        "initialization", "intent", "tool_routing", "rag", "context_building",
        "provider_pii_redaction", "llm_generation", "persistence", "emotion_update",
        "cache", "cache_update", "background_task", "hybrid", "provider_http", "grounding",
        "reranker_total",
    }
)
_MODEL_PROFILES = frozenset({"default", "flash", "reasoning", "vision"})
_PURPOSES = frozenset(
    {
        "unknown", "chat_response", "query_rewrite", "context_assessment", "thinking_loop",
        "memory_extraction", "memory_reconciliation", "private_summary", "community_summary",
        "conversation_summary", "emotion_labelling",
    }
)
_CAPABILITY_PROFILES = frozenset(
    {
        "text", "structured_output+text", "streaming+text", "streaming+structured_output+text",
        "structured_output+text+tool_calling", "structured_output+text+vision",
        "streaming+structured_output+text+vision",
        "structured_output+text+tool_calling+vision",
    }
)
_JOB_TYPES = frozenset(
    {
        "memory_extraction.v1", "thread_memory_extraction.v1", "thread_summary.v1",
        "private_summary.v1",
        "community_summary.v1",
        "visual_memory.v1", "user_state_cache.v1", "private_summary_cache.v1",
        "community_state.v1", "core_memory_consolidation.v1", "memory_reflection.v1",
        "data_export.v1", "guild_clear.v1", "account_erasure.v1",
    }
)
_ALLOWED_VALUES: dict[str, frozenset[str]] = {
    "mode": frozenset({"advanced", "agentic", "community", "companion"}),
    "lane": frozenset(lane.value for lane in Lane),
    "kind": frozenset(kind.value for kind in BudgetKind),
    "extended": frozenset({"true", "false"}),
    "source": frozenset(LABEL_SOURCES),
    "step_kind": frozenset(kind.value for kind in StepKind),
    "method": frozenset({"GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"}),
    "status_class": frozenset({"1xx", "2xx", "3xx", "4xx", "5xx", "cancelled"}),
    "provider": frozenset(
        {"deepseek", "gemini", "groq", "voyage", "jina", "cohere", "local", "deterministic"}
    ),
    "status": frozenset(
        {
            "ok", "error", "cancelled", "degraded", "hit", "miss", "ready", "not_ready",
            "read", "write", "succeeded", "retry_scheduled", "dead_letter", "released",
            "allow", "block", "quarantine", "verified", "abstained", "rejected",
        }
    ),
    "token_type": frozenset({"input", "output", "total"}),
    "outcome": frozenset(
        {"skipped_rules", "cache_hit", "llm", "failed", "overridden", "resumed", "cancelled"}
        | {"global"}
        | {"primary", "fallback", "fused"}
        # Web search (ADV-013): why a search ran, and what became of the decision.
        | {"required", "theory", "maybe", "deferred", "refine"}
        | {"ok", "empty", "timeout", "error"}
        | {reason.value for reason in AgentStopReason}
    ),
    "cache_outcome": frozenset(
        {
            "hit", "miss", "bypass", "stale", "incompatible_version", "acl_mismatch",
            "malformed", "legacy_miss", "write", "write_failed", "corpus_unavailable",
            "unavailable", "identity_mismatch", "expired", "stale_version", "not_cacheable",
            "write_unavailable",
        }
    ),
    "dependency": frozenset(
        {
            "postgresql",
            "redis",
            "qdrant",
            "qdrant_index_identity",
            "llm_config",
            "llm_provider",
        }
    ),
    "failure_class": frozenset(
        {
            "none", "unhandled", "unknown", "timeout", "transport", "rate_limit",
            "provider_5xx", "auth_config", "billing", "token_overflow", "invalid_response",
            "provider_unavailable", "circuit_open", "bulkhead_rejected", "budget_exhausted",
            "deadline_exceeded", "no_compatible_provider", "client_cancelled", "output_leakage",
            "cross_tenant_denial", "grounding_failed", "dependency_unavailable",
            "queue_failure", "privacy_rejected",
        }
    ),
    "fallback_reason": frozenset(
        {
            "none", "timeout", "transport", "rate_limited", "provider_unavailable",
            "breaker_open", "circuit_open", "rate_limit", "provider_5xx",
            "invalid_response", "privacy_rejected", "provider_billing", "busy", "failed",
        }
    ),
}
_STATIC_ALLOWLISTS: dict[str, frozenset[str]] = {
    "field": frozenset(LABEL_VALUES_BY_FIELD).union(NUMERIC_FIELDS),
    "value": frozenset().union(*LABEL_VALUES_BY_FIELD.values()),
    "route": _ROUTES,
    "stage": _STAGES,
    "model_profile": _MODEL_PROFILES,
    "purpose": _PURPOSES,
    "capability_profile": _CAPABILITY_PROFILES,
    "job_type": _JOB_TYPES,
}
# Registries grow at import time, so these allowlists are read on every call.
_REGISTRY_ALLOWLISTS = {
    "step": registered_step_names,
    "node": registered_agent_nodes,
    "tool": registered_tool_names,
}
_SPAN_NAME_OVERRIDES = {TraceOperation.LLM_PROVIDER: "chat"}


def _allowed_values(name: str) -> frozenset[str]:
    if name in _REGISTRY_ALLOWLISTS:
        return _REGISTRY_ALLOWLISTS[name]()
    return _STATIC_ALLOWLISTS.get(name) or _ALLOWED_VALUES.get(name, frozenset())


_TRACEPARENT = "traceparent"


def _links_from(traceparent: str | None) -> list[Link]:
    """A malformed traceparent yields no link rather than an error."""
    if not traceparent:
        return []
    span_context = trace.get_current_span(
        extract({_TRACEPARENT: traceparent})
    ).get_span_context()
    return [Link(span_context)] if span_context.is_valid else []


class _DimensionLimiter:
    """Guarantee bounded series count and reject content-shaped label values."""

    def __init__(self) -> None:
        self._values: dict[str, set[str]] = {}
        self._lock = threading.Lock()

    def attributes(self, dimensions: TelemetryDimensions) -> dict[str, str]:
        result: dict[str, str] = {}
        for item in fields(dimensions):
            value = getattr(dimensions, item.name)
            if value is None:
                continue
            normalized = value if value in _allowed_values(item.name) else "other"
            with self._lock:
                known = self._values.setdefault(item.name, set())
                if normalized not in known and len(known) >= _MAX_VALUES_PER_DIMENSION:
                    normalized = "other"
                known.add(normalized)
            result[f"chisa.{item.name}"] = normalized
        return result



_MAX_TOKEN_COUNT = 10_000_000
_MAX_WEB_RESULTS = 100
# Section names come from a closed enum, so the attribute keys stay bounded (MON-012).
_PACK_SECTIONS = frozenset(section.value for section in PackSection)


class _OtelSpanHandle:
    def __init__(self, span: trace.Span, limiter: _DimensionLimiter) -> None:
        self._span = span
        self._limiter = limiter
        self._status_set = False

    def set_dimensions(self, dimensions: TelemetryDimensions) -> None:
        for key, value in self._limiter.attributes(dimensions).items():
            self._span.set_attribute(key, value)

    def set_turn(self, turn_id: UUID) -> None:
        if isinstance(turn_id, UUID):
            self._span.set_attribute("chisa.turn_id", str(turn_id))

    def set_token_usage(self, input_tokens: int, output_tokens: int) -> None:
        for key, value in (
            (gen_ai.GEN_AI_USAGE_INPUT_TOKENS, input_tokens),
            (gen_ai.GEN_AI_USAGE_OUTPUT_TOKENS, output_tokens),
        ):
            if isinstance(value, int) and 0 <= value <= _MAX_TOKEN_COUNT:
                self._span.set_attribute(key, value)

    def set_section_tokens(self, tokens: Mapping[str, int]) -> None:
        for section, count in tokens.items():
            valid = isinstance(count, int) and 0 <= count <= _MAX_TOKEN_COUNT
            if section in _PACK_SECTIONS and valid:
                self._span.set_attribute(f"chisa.pack.tokens.{section}", count)

    def set_web_search(self, results: int, timed_out: bool) -> None:
        if isinstance(results, int) and 0 <= results <= _MAX_WEB_RESULTS:
            self._span.set_attribute("chisa.web.results", results)
        self._span.set_attribute("chisa.web.timed_out", bool(timed_out))

    def set_status(self, status: str, failure_class: str | None = None) -> None:
        self._status_set = True
        safe_status = status if status in {"ok", "error", "cancelled", "degraded"} else "error"
        self._span.set_attribute("chisa.status", safe_status)
        if failure_class is not None:
            attrs = self._limiter.attributes(
                TelemetryDimensions(failure_class=failure_class)
            )
            for key, value in attrs.items():
                self._span.set_attribute(key, value)
        if safe_status in {"error", "cancelled"}:
            self._span.set_status(Status(StatusCode.ERROR))
        else:
            self._span.set_status(Status(StatusCode.OK))


class OpenTelemetryOperationalTelemetry(IOperationalTelemetry):
    """Maps a fixed signal taxonomy to OTel instruments with bounded labels."""

    def __init__(self, tracer: trace.Tracer, meter: metrics.Meter) -> None:
        self._tracer = tracer
        self._limiter = _DimensionLimiter()
        self._counters = {
            signal: meter.create_counter(signal.value, unit="{event}") for signal in CounterSignal
        }
        self._histograms = {
            signal: meter.create_histogram(
                signal.value,
                unit="1" if signal is HistogramSignal.RAG_RETRIEVAL_SCORE else "s",
            )
            for signal in HistogramSignal
        }
        self._gauges = {
            signal: meter.create_up_down_counter(
                signal.value,
                unit="s" if signal is GaugeSignal.WORKER_QUEUE_OLDEST_READY_AGE else "{value}",
            )
            for signal in GaugeSignal
        }
        self._gauge_values: dict[tuple[GaugeSignal, tuple[tuple[str, str], ...]], float] = {}
        self._gauge_lock = threading.Lock()

    @contextmanager
    def span(
        self,
        operation: TraceOperation,
        dimensions: TelemetryDimensions,
        link: str | None = None,
    ) -> Iterator[SpanHandle]:
        attributes = self._limiter.attributes(dimensions)
        attributes.update(self._genai_attributes(operation, attributes))
        with self._tracer.start_as_current_span(
            _SPAN_NAME_OVERRIDES.get(operation, operation.value),
            attributes=attributes,
            links=_links_from(link),
            record_exception=False,
            set_status_on_exception=False,
        ) as current_span:
            handle = _OtelSpanHandle(current_span, self._limiter)
            try:
                yield handle
            except BaseException:
                if not handle._status_set:
                    handle.set_status("error", "unhandled")
                raise

    @contextmanager
    def step(self, step: PipelineStep) -> Iterator[SpanHandle]:
        dimensions = TelemetryDimensions(step=step.name, step_kind=step.kind.value)
        with self.span(TraceOperation.AI_STEP, dimensions) as handle:
            yield handle

    def current_traceparent(self) -> str | None:
        span_context = trace.get_current_span().get_span_context()
        if not span_context.is_valid:
            return None
        carrier: dict[str, str] = {}
        inject(carrier)
        return carrier.get(_TRACEPARENT)

    @staticmethod
    def _genai_attributes(
        operation: TraceOperation, attributes: dict[str, str]
    ) -> dict[str, str]:
        if operation is TraceOperation.LLM_PROVIDER:
            result = {gen_ai.GEN_AI_OPERATION_NAME: "chat"}
            if "chisa.provider" in attributes:
                result[gen_ai.GEN_AI_SYSTEM] = attributes["chisa.provider"]
            if "chisa.model_profile" in attributes:
                result[gen_ai.GEN_AI_REQUEST_MODEL] = attributes["chisa.model_profile"]
            return result
        if operation is TraceOperation.EXECUTE_TOOL and "chisa.tool" in attributes:
            return {gen_ai.GEN_AI_TOOL_NAME: attributes["chisa.tool"]}
        return {}

    def count(
        self,
        signal: CounterSignal,
        dimensions: TelemetryDimensions,
        amount: int = 1,
    ) -> None:
        if amount < 0:
            return
        self._counters[signal].add(amount, self._limiter.attributes(dimensions))

    def observe(
        self,
        signal: HistogramSignal,
        value_seconds: float,
        dimensions: TelemetryDimensions,
    ) -> None:
        if value_seconds < 0:
            return
        self._histograms[signal].record(value_seconds, self._limiter.attributes(dimensions))

    def set_gauge(
        self,
        signal: GaugeSignal,
        value: int | float,
        dimensions: TelemetryDimensions,
    ) -> None:
        attributes = self._limiter.attributes(dimensions)
        key = (signal, tuple(sorted(attributes.items())))
        with self._gauge_lock:
            previous = self._gauge_values.get(key, 0.0)
            current = float(value)
            self._gauge_values[key] = current
        self._gauges[signal].add(current - previous, attributes)


class DelegatingOperationalTelemetry(IOperationalTelemetry):
    """Stable injected reference whose backend is swapped once during startup."""

    def __init__(self, target: IOperationalTelemetry) -> None:
        self._target = target
        self._lock = threading.Lock()

    def replace(self, target: IOperationalTelemetry) -> None:
        with self._lock:
            self._target = target

    @contextmanager
    def span(
        self,
        operation: TraceOperation,
        dimensions: TelemetryDimensions,
        link: str | None = None,
    ) -> Iterator[SpanHandle]:
        with self._guarded(
            lambda: self._target.span(operation, dimensions, link),
            lambda: NoopOperationalTelemetry().span(operation, dimensions),
        ) as handle:
            yield handle

    @contextmanager
    def step(self, step: PipelineStep) -> Iterator[SpanHandle]:
        with self._guarded(
            lambda: self._target.step(step),
            lambda: NoopOperationalTelemetry().step(step),
        ) as handle:
            yield handle

    def current_traceparent(self) -> str | None:
        try:
            return self._target.current_traceparent()
        except Exception:  # noqa: BLE001 - telemetry must never break a request
            return None

    @contextmanager
    def _guarded(self, open_target: Any, open_noop: Any) -> Iterator[SpanHandle]:
        try:
            span_context = open_target()
            handle = span_context.__enter__()
        except Exception:
            with open_noop() as noop:
                yield noop
            return
        try:
            yield handle
        except BaseException as application_error:
            self._close_span(span_context, application_error)
            raise
        else:
            self._close_span(span_context, None)

    @staticmethod
    def _close_span(span_context: Any, error: BaseException | None) -> None:
        try:
            if error is None:
                span_context.__exit__(None, None, None)
            else:
                span_context.__exit__(type(error), error, error.__traceback__)
        except Exception:
            return None

    def count(
        self,
        signal: CounterSignal,
        dimensions: TelemetryDimensions,
        amount: int = 1,
    ) -> None:
        try:
            self._target.count(signal, dimensions, amount)
        except Exception:
            return None

    def observe(
        self,
        signal: HistogramSignal,
        value_seconds: float,
        dimensions: TelemetryDimensions,
    ) -> None:
        try:
            self._target.observe(signal, value_seconds, dimensions)
        except Exception:
            return None

    def set_gauge(
        self,
        signal: GaugeSignal,
        value: int | float,
        dimensions: TelemetryDimensions,
    ) -> None:
        try:
            self._target.set_gauge(signal, value, dimensions)
        except Exception:
            return None
