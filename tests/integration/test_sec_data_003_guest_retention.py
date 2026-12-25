"""Guest retention against isolated PostgreSQL: only expired guest threads go (SEC-DATA-003)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select, update

from app.domain.models.thread import ChatMode, TurnRecord
from app.infrastructure.background.guest_retention import (
    GuestRetentionSweeper,
    PostgresGuestThreadPurger,
)
from app.infrastructure.database.engine import AsyncSessionFactory
from app.infrastructure.database.models.account import AccountModel
from app.infrastructure.database.models.thread import (
    ThreadModel,
    ThreadSummaryModel,
    ThreadTurnModel,
)
from app.infrastructure.database.models.user import User
from app.infrastructure.database.repositories.thread_store import PostgresThreadStore

RETENTION_DAYS = 30


@pytest.fixture
def store() -> PostgresThreadStore:
    return PostgresThreadStore(AsyncSessionFactory)


@pytest.fixture
def purger() -> PostgresGuestThreadPurger:
    return PostgresGuestThreadPurger(AsyncSessionFactory)


def _sweeper(purger, batch_size: int = 500, max_batches: int = 100) -> GuestRetentionSweeper:
    return GuestRetentionSweeper(
        purger,
        enabled=True,
        retention_days=RETENTION_DAYS,
        interval_seconds=3_600.0,
        batch_size=batch_size,
        max_batches=max_batches,
    )


async def _age(thread_id: UUID, days: int) -> None:
    async with AsyncSessionFactory() as session:
        await session.execute(
            update(ThreadModel)
            .where(ThreadModel.id == thread_id)
            .values(created_at=datetime.now(UTC) - timedelta(days=days))
        )
        await session.commit()


async def _fill(store: PostgresThreadStore, *, owner: str, guest: bool, days: int, channel="web"):
    thread = await store.create(owner, channel, ChatMode.ADVANCED, is_guest=guest)
    await store.save_turn(
        TurnRecord(
            thread_id=thread.id,
            turn_id=uuid4(),
            question="Question?",
            answer="Answer.",
            mode_requested=ChatMode.ADVANCED,
            mode_effective=ChatMode.ADVANCED,
            lane="advanced",
            status="answered",
        )
    )
    async with AsyncSessionFactory() as session:
        session.add(
            ThreadSummaryModel(
                thread_id=thread.id, summary="s", version=1, covered_turn_id=uuid4()
            )
        )
        await session.commit()
    await _age(thread.id, days)
    return thread.id


async def _rows(thread_id: UUID) -> tuple[int, int, int]:
    async with AsyncSessionFactory() as session:
        threads = await session.scalar(
            select(func.count()).select_from(ThreadModel).where(ThreadModel.id == thread_id)
        )
        turns = await session.scalar(
            select(func.count())
            .select_from(ThreadTurnModel)
            .where(ThreadTurnModel.thread_id == thread_id)
        )
        summaries = await session.scalar(
            select(func.count())
            .select_from(ThreadSummaryModel)
            .where(ThreadSummaryModel.thread_id == thread_id)
        )
    return threads, turns, summaries


async def test_an_expired_guest_thread_goes_with_its_turns_and_summary(store, purger) -> None:
    expired = await _fill(store, owner=f"g-{uuid4()}", guest=True, days=RETENTION_DAYS + 1)

    await _sweeper(purger).sweep_once()

    assert await _rows(expired) == (0, 0, 0)


async def test_a_guest_thread_inside_the_window_stays(store, purger) -> None:
    fresh = await _fill(store, owner=f"g-{uuid4()}", guest=True, days=RETENTION_DAYS - 1)

    await _sweeper(purger).sweep_once()

    assert await _rows(fresh) == (1, 1, 1)


async def test_member_threads_of_any_age_stay(store, purger) -> None:
    ancient = await _fill(store, owner=f"m-{uuid4()}", guest=False, days=3_650)
    discord = await _fill(
        store, owner=f"d-{uuid4()}", guest=False, days=400, channel="discord"
    )

    await _sweeper(purger).sweep_once()

    assert await _rows(ancient) == (1, 1, 1)
    assert await _rows(discord) == (1, 1, 1)


async def test_a_marked_thread_whose_owner_has_an_account_is_never_deleted(
    store, purger
) -> None:
    account_id = uuid4()
    async with AsyncSessionFactory() as session:
        session.add(AccountModel(id=account_id))
        await session.commit()
    mislabeled = await _fill(store, owner=str(account_id), guest=True, days=400)

    await _sweeper(purger).sweep_once()

    assert await _rows(mislabeled) == (1, 1, 1)


async def test_a_marked_thread_whose_owner_has_a_user_row_is_never_deleted(
    store, purger
) -> None:
    user_id = uuid4()
    async with AsyncSessionFactory() as session:
        session.add(User(id=user_id, username=f"it-{user_id}"))
        await session.commit()
    mislabeled = await _fill(store, owner=str(user_id), guest=True, days=400)

    await _sweeper(purger).sweep_once()

    assert await _rows(mislabeled) == (1, 1, 1)


async def test_running_twice_is_a_no_op_the_second_time(store, purger) -> None:
    owner = f"g-{uuid4()}"
    for _ in range(3):
        await _fill(store, owner=owner, guest=True, days=RETENTION_DAYS + 5)

    first = await _sweeper(purger).sweep_once()
    second = await _sweeper(purger).sweep_once()

    assert first >= 3
    assert second == 0


async def test_deletion_is_bounded_by_the_batch_size(store, purger) -> None:
    owner = f"g-{uuid4()}"
    ids = [await _fill(store, owner=owner, guest=True, days=RETENTION_DAYS + 5) for _ in range(5)]
    cutoff = datetime.now(UTC) - timedelta(days=RETENTION_DAYS)

    removed = await purger.purge_batch(cutoff, 2)

    assert removed == 2
    remaining = [(await _rows(thread_id))[0] for thread_id in ids]
    assert sum(remaining) == 3
