"""Real OTel adapter over in-memory exporters, for tests that assert on exported spans.

Usage::

    capture = OtelCapture()
    with capture.telemetry.step(PREPARE):
        ...
    spans = capture.spans()                 # finished spans, oldest first
    by_name = capture.spans_named("ai.step")
    capture.attribute_text()                # every attribute of every span, for canary scans

Build one per test; it owns its own TracerProvider so nothing leaks between tests.
"""

from __future__ import annotations

from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from app.infrastructure.observability.otel import OpenTelemetryOperationalTelemetry


class OtelCapture:
    def __init__(self) -> None:
        self.exporter = InMemorySpanExporter()
        provider = TracerProvider()
        provider.add_span_processor(SimpleSpanProcessor(self.exporter))
        self.metric_reader = InMemoryMetricReader()
        meter_provider = MeterProvider(metric_readers=(self.metric_reader,))
        self.telemetry = OpenTelemetryOperationalTelemetry(
            provider.get_tracer("otel-capture"), meter_provider.get_meter("otel-capture")
        )

    def spans(self) -> list[ReadableSpan]:
        return list(self.exporter.get_finished_spans())

    def spans_named(self, name: str) -> list[ReadableSpan]:
        return [span for span in self.spans() if span.name == name]

    def attribute_text(self) -> str:
        parts: list[str] = []
        for span in self.spans():
            parts.append(span.name)
            parts.extend(f"{key}={value}" for key, value in (span.attributes or {}).items())
            parts.extend(str(link.attributes) for link in span.links)
        return "\n".join(parts)
