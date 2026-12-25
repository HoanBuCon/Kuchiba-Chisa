"""Guest-to-account transfer against isolated PostgreSQL (IAM-008, SEC-DATA-003)."""

from __future__ import annotations

from uuid import uuid4

import pytest
from sqlalchemy import select

from app.domain.models.thread import ChatMode
from app.infrastructure.database.engine import AsyncSessionFactory
from app.infrastructure.database.models.thread import ThreadModel
from app.infrastructure.database.repositories.thread_store import (
    PostgresGuestThreadTransfer,
    PostgresThreadStore,
)


@pytest.fixture
def store() -> PostgresThreadStore:
    return PostgresThreadStore(AsyncSessionFactory)


@pytest.fixture
def transfer() -> PostgresGuestThreadTransfer:
    return PostgresGuestThreadTransfer(AsyncSessionFactory)


async def _row(thread_id) -> ThreadModel:
    async with AsyncSessionFactory() as session:
        query = select(ThreadModel).where(ThreadModel.id == thread_id)
        return (await session.execute(query)).scalar_one()


async def test_consent_moves_the_guest_thread_once_and_clears_the_guest_flag(store, transfer):
    guest, account = str(uuid4()), str(uuid4())
    thread = await store.create(guest, "web", ChatMode.ADVANCED, is_guest=True)

    assert await transfer.move_guest_threads(guest, account) == 1
    assert await transfer.move_guest_threads(guest, account) == 0

    row = await _row(thread.id)
    assert (row.owner_principal, row.is_guest) == (account, False)


async def test_other_owners_and_channels_never_move(store, transfer):
    guest, other, account = str(uuid4()), str(uuid4()), str(uuid4())
    foreign = await store.create(other, "web", ChatMode.ADVANCED, is_guest=True)
    discord = await store.create(guest, "discord", ChatMode.ADVANCED, is_guest=True)
    member = await store.create(guest, "web", ChatMode.ADVANCED, is_guest=False)

    assert await transfer.move_guest_threads(guest, account) == 0

    assert (await _row(foreign.id)).owner_principal == other
    assert (await _row(discord.id)).owner_principal == guest
    assert (await _row(member.id)).owner_principal == guest
