"""MON-060: the v1 visualizer, its tracker and its Redis keys are gone."""

from __future__ import annotations

import importlib
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
REMOVED_REDIS_NAMES = ("chisa:pipeline_history", "chisa:pipeline_events")


def test_pipeline_tracker_module_is_gone() -> None:
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("app.infrastructure.logging.pipeline_tracker")


def test_no_runtime_code_writes_the_removed_redis_keys() -> None:
    offenders = [
        str(path.relative_to(REPO_ROOT))
        for root in ("app", "scripts", "evals")
        if (REPO_ROOT / root).is_dir()
        for path in (REPO_ROOT / root).rglob("*.py")
        if any(name in path.read_text(encoding="utf-8") for name in REMOVED_REDIS_NAMES)
    ]
    assert offenders == []


def test_llm_log_request_id_is_the_opentelemetry_trace_id() -> None:
    from opentelemetry import trace
    from opentelemetry.sdk.trace import TracerProvider

    from app.infrastructure.logging.llm_logger import _current_request_id

    assert _current_request_id() is None
    with TracerProvider().get_tracer(__name__).start_as_current_span("turn") as span:
        expected = format(span.get_span_context().trace_id, "032x")
        assert _current_request_id() == expected
    assert trace.get_current_span().get_span_context().is_valid is False
