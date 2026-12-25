"""Waiting for memory extraction on the outbox: terminal rows, a quiet queue, no guessed sleeps."""

from collections.abc import Sequence
from uuid import UUID, uuid4

import pytest

from evals.memory.jobs import (
    JobSnapshot,
    SettleTimeoutError,
    extraction_key,
    wait_until_settled,
)

PRINCIPAL = uuid4()


class Script:
    """Replays snapshots in order and a clock that only moves when the waiter sleeps."""

    def __init__(self, snapshots: list[JobSnapshot]) -> None:
        self._snapshots = snapshots
        self.polls = 0
        self.now = 0.0

    async def snapshot(self, principal_id: UUID, keys: Sequence[str]) -> JobSnapshot:
        assert principal_id == PRINCIPAL
        shot = self._snapshots[min(self.polls, len(self._snapshots) - 1)]
        self.polls += 1
        return shot

    def clock(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.now += seconds


async def _wait(script: Script, keys: list[str], **options: float):
    return await wait_until_settled(
        script, PRINCIPAL, keys, clock=script.clock, sleep=script.sleep, **options
    )


def test_the_key_matches_the_outbox_idempotency_key() -> None:
    assert extraction_key("th", "tu") == "thread-memory:th:tu"


async def test_waits_for_a_running_job_and_a_quiet_queue() -> None:
    key = extraction_key("t", "1")
    script = Script(
        [
            JobSnapshot({key: "pending"}, open_jobs=1),
            JobSnapshot({key: "running"}, open_jobs=1),
            JobSnapshot({key: "succeeded"}, open_jobs=0),
            JobSnapshot({key: "succeeded"}, open_jobs=0),
        ]
    )

    outcome = await _wait(script, [key])

    assert (outcome.turns, outcome.queued, outcome.succeeded, outcome.failed) == (1, 1, 1, ())
    assert script.polls == 4


async def test_a_follow_up_job_keeps_the_wait_going() -> None:
    key = extraction_key("t", "1")
    script = Script(
        [
            JobSnapshot({key: "succeeded"}, open_jobs=0),
            JobSnapshot({key: "succeeded"}, open_jobs=1),
            JobSnapshot({key: "succeeded"}, open_jobs=0),
            JobSnapshot({key: "succeeded"}, open_jobs=0),
        ]
    )

    await _wait(script, [key])

    assert script.polls == 4


async def test_a_job_that_never_appears_settles_as_not_queued_after_the_grace() -> None:
    script = Script([JobSnapshot()])

    outcome = await _wait(script, [extraction_key("t", "1")], grace=3.0, interval=1.0)

    assert (outcome.turns, outcome.queued) == (1, 0)
    assert script.now >= 3.0


async def test_a_dead_letter_is_reported_not_hidden() -> None:
    key = extraction_key("t", "1")
    script = Script([JobSnapshot({key: "dead_letter"})])

    outcome = await _wait(script, [key])

    assert outcome.failed == (key,)


async def test_times_out_when_the_worker_never_finishes() -> None:
    key = extraction_key("t", "1")
    script = Script([JobSnapshot({key: "pending"}, open_jobs=1)])

    with pytest.raises(SettleTimeoutError, match="still open"):
        await _wait(script, [key], deadline_seconds=5.0, interval=1.0)
