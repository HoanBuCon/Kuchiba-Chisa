"""A logger from app.shared.logging goes through the production pipeline unchanged (R-064)."""

from __future__ import annotations

import json
import logging

import pytest
import structlog
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider

from app.config.settings import settings
from app.infrastructure.logging import logger as app_logger
from app.shared.logging import get_logger
from app.shared.utils.logger import get_logger as legacy_get_logger


def test_shared_logger_emits_the_production_json_record(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(settings, "APP_ENV", "production")
    monkeypatch.setattr(settings, "APP_LOG_FILE", "")
    caplog.set_level(logging.INFO)
    tracer = TracerProvider().get_tracer("logging-seam")
    try:
        app_logger.configure_logging()
        with tracer.start_as_current_span("turn"):
            context = trace.get_current_span().get_span_context()
            get_logger("chisa.seam").info("Seam event", thread_id="t-1", query="secret words")
    finally:
        structlog.reset_defaults()

    record = json.loads(caplog.records[-1].getMessage())
    assert record.pop("timestamp")
    assert record == {
        "event": "Seam event",
        "thread_id": "t-1",
        "query": "[redacted:12 chars]",
        "logger": "chisa.seam",
        "level": "info",
        "service": "chisa-api",
        "env": "production",
        "trace_id": format(context.trace_id, "032x"),
        "span_id": format(context.span_id, "016x"),
    }


def test_every_import_path_is_the_same_factory() -> None:
    assert legacy_get_logger is get_logger
    assert app_logger.get_logger is get_logger
