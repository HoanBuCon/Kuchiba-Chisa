"""The guest retention sweep drains in bounded batches and reports counts only (SEC-DATA-003)."""

import asyncio
from datetime import UTC, datetime, timedelta

from app.infrastructure.background.guest_retention import GuestRetentionSweeper

NOW = datetime(2026, 12, 7, 3, 0, tzinfo=UTC)


class Purger:
    def __init__(self, stored: int, fail_after: int | None = None) -> None:
        self.stored = stored
        self.fail_after = fail_after
        self.calls: list[tuple[datetime, int]] = []

    async def purge_batch(self, cutoff: datetime, limit: int) -> int:
        if self.fail_after is not None and len(self.calls) >= self.fail_after:
            raise OSError("database went away")
        self.calls.append((cutoff, limit))
        removed = min(self.stored, limit)
        self.stored -= removed
        return removed


def _sweeper(purger: Purger, **overrides) -> GuestRetentionSweeper:
    options = {
        "enabled": True,
        "retention_days": 30,
        "interval_seconds": 3_600.0,
        "batch_size": 10,
        "max_batches": 100,
        "clock": lambda: NOW,
    }
    return GuestRetentionSweeper(purger, **{**options, **overrides})


async def test_cutoff_is_the_retention_window_before_now() -> None:
    purger = Purger(stored=3)

    await _sweeper(purger).sweep_once()

    assert purger.calls[0][0] == NOW - timedelta(days=30)


async def test_deletion_is_batched_until_a_short_batch() -> None:
    purger = Purger(stored=25)

    removed = await _sweeper(purger, batch_size=10).sweep_once()

    assert removed == 25
    assert [limit for _, limit in purger.calls] == [10, 10, 10]


async def test_a_full_last_batch_costs_one_empty_probe() -> None:
    purger = Purger(stored=20)

    removed = await _sweeper(purger, batch_size=10).sweep_once()

    assert removed == 20
    assert len(purger.calls) == 3


async def test_a_second_sweep_has_nothing_left_to_do() -> None:
    purger = Purger(stored=7)
    sweeper = _sweeper(purger)

    first = await sweeper.sweep_once()
    second = await sweeper.sweep_once()

    assert (first, second) == (7, 0)


async def test_one_sweep_is_capped_so_a_backlog_cannot_hog_the_worker() -> None:
    purger = Purger(stored=1_000)

    removed = await _sweeper(purger, batch_size=10, max_batches=3).sweep_once()

    assert removed == 30
    assert purger.stored == 970


async def test_disabled_sweeper_deletes_nothing() -> None:
    purger = Purger(stored=5)

    removed = await _sweeper(purger, enabled=False).sweep_once()

    assert removed == 0
    assert purger.calls == []


async def test_run_survives_a_failed_sweep_and_stops_on_request() -> None:
    purger = Purger(stored=5, fail_after=0)
    stop = asyncio.Event()
    sweeper = _sweeper(purger, interval_seconds=0.01)

    task = asyncio.create_task(sweeper.run(stop))
    await asyncio.sleep(0.05)
    stop.set()
    await asyncio.wait_for(task, timeout=1)

    assert purger.stored == 5


async def test_run_does_not_start_when_disabled() -> None:
    purger = Purger(stored=5)

    await asyncio.wait_for(_sweeper(purger, enabled=False).run(asyncio.Event()), timeout=1)

    assert purger.calls == []
