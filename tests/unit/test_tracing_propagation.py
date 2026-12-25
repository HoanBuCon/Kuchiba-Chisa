"""Turn-to-job trace links and log correlation (MON-015)."""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.application.background.worker import DurableBackgroundWorker
from app.domain.interfaces.observability import TelemetryDimensions, TraceOperation
from app.domain.models.background_job import (
    BackgroundJobStatus,
    BackgroundJobType,
    ClaimedBackgroundJob,
    trace_link,
)
from app.domain.models.thread import ChatMode, TurnRecord
from app.infrastructure.database.repositories.turn_commit import PostgresTurnCommit
from app.infrastructure.logging.logger import _add_trace_context
from app.shared.utils.user_identity import normalize_user_id_str
from tests.support.otel_capture import OtelCapture

OWNER = normalize_user_id_str("trace-owner")
VALID = "00-" + "ab" * 16 + "-" + "cd" * 8 + "-01"


class _Session:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc) -> None:
        return None

    async def execute(self, statement):
        return SimpleNamespace(rowcount=1)

    async def commit(self) -> None:
        return None


class _Queue:
    def __init__(self) -> None:
        self.jobs = []

    async def enqueue(self, session, submission) -> uuid.UUID:
        self.jobs.append(submission)
        return uuid.uuid4()


def _record() -> TurnRecord:
    return TurnRecord(
        thread_id=uuid.uuid4(),
        turn_id=uuid.uuid4(),
        question="q",
        answer="a",
        mode_requested=ChatMode.ADVANCED,
        mode_effective=ChatMode.ADVANCED,
        lane="advanced",
        status="grounded",
    )


def _claimed(payload: dict, attempt: int = 1) -> ClaimedBackgroundJob:
    return ClaimedBackgroundJob(
        job_id=uuid.uuid4(),
        job_type=BackgroundJobType.THREAD_SUMMARY,
        idempotency_key=f"job:{uuid.uuid4()}",
        payload=payload,
        payload_version=1,
        principal_id=uuid.uuid4(),
        tenant_id=None,
        attempt_count=attempt,
        max_attempts=3,
        lease_owner="w",
        lease_token=uuid.uuid4(),
        lease_expires_at=datetime.now(UTC) + timedelta(minutes=5),
    )


def _worker(capture: OtelCapture, handler) -> DurableBackgroundWorker:
    queue = AsyncMock()
    queue.fail.return_value = BackgroundJobStatus.RETRY_SCHEDULED
    return DurableBackgroundWorker(
        queue=queue,
        handlers={BackgroundJobType.THREAD_SUMMARY: handler},
        worker_id="w",
        telemetry=capture.telemetry,
    )


async def test_jobs_queued_in_a_turn_span_carry_its_traceparent() -> None:
    capture, queue = OtelCapture(), _Queue()
    commit = PostgresTurnCommit(lambda: _Session(), queue=queue, telemetry=capture.telemetry)

    with capture.telemetry.span(TraceOperation.CHAT_TURN, TelemetryDimensions()):
        await commit.commit(_record(), OWNER, {}, remember=True, summary_version=1)

    (turn,) = capture.spans_named("chat.turn")
    assert len(queue.jobs) == 2
    for job in queue.jobs:
        stored = trace_link(job.payload)
        assert stored is not None
        assert stored.split("-")[1] == format(turn.context.trace_id, "032x")


async def test_no_active_span_leaves_the_payload_untouched() -> None:
    queue = _Queue()

    await PostgresTurnCommit(lambda: _Session(), queue=queue).commit(
        _record(), OWNER, {}, summary_version=1
    )

    assert "trace_id" not in queue.jobs[0].payload


async def test_worker_span_links_to_the_queuing_turn_and_keeps_it_on_retry() -> None:
    capture = OtelCapture()
    worker = _worker(capture, AsyncMock(side_effect=[RuntimeError("boom"), None]))
    job = _claimed({"trace_id": VALID})

    await worker._execute(job)
    await worker._execute(replace(job, attempt_count=2))

    spans = capture.spans_named("worker.job")
    assert len(spans) == 2
    for span in spans:
        (link,) = span.links
        assert format(link.context.trace_id, "032x") == "ab" * 16


@pytest.mark.parametrize(
    "stored", [None, "", "garbage", 42, "ab" * 16, "00-" + "0" * 32 + "-" + "cd" * 8 + "-01"]
)
async def test_legacy_or_invalid_stored_values_are_ignored(stored) -> None:
    capture = OtelCapture()
    worker = _worker(capture, AsyncMock())
    payload = {} if stored is None else {"trace_id": stored}

    await asyncio.wait_for(worker._execute(_claimed(payload)), 5)

    (span,) = capture.spans_named("worker.job")
    assert span.links == ()


def test_log_processor_adds_ids_of_the_current_span() -> None:
    capture = OtelCapture()

    with capture.telemetry.span(TraceOperation.CHAT_TURN, TelemetryDimensions()):
        event = _add_trace_context(None, "info", {"event": "x"})

    (span,) = capture.spans_named("chat.turn")
    assert event["trace_id"] == format(span.context.trace_id, "032x")
    assert event["span_id"] == format(span.context.span_id, "016x")


def test_log_processor_omits_ids_without_a_span() -> None:
    event = _add_trace_context(None, "info", {"event": "x"})

    assert "trace_id" not in event and "span_id" not in event
