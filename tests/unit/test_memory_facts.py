"""MEM-004: facts carry a time of validity; a changed fact closes the old one, never deletes it."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest

from app.domain.interfaces.memory_facts import MemoryFact
from app.domain.services.fact_ledger import FactLedger
from app.infrastructure.database.repositories.core_memory_store import SqlAlchemyPersonalDataPurge
from app.infrastructure.database.repositories.memory_fact_repository import (
    SqlAlchemyMemoryFactRepository,
)

OWNER = str(uuid4())
START = datetime(2026, 12, 1, tzinfo=UTC)


class _InMemoryFacts:
    def __init__(self) -> None:
        self.rows: dict[UUID, MemoryFact] = {}

    async def current(self, owner: str, subject: str, predicate: str) -> MemoryFact | None:
        return next(
            (
                fact
                for fact in self.rows.values()
                if (fact.owner, fact.subject, fact.predicate) == (owner, subject, predicate)
                and fact.is_current
            ),
            None,
        )

    async def add(self, fact: MemoryFact) -> None:
        self.rows[fact.fact_id] = fact

    async def close(self, fact_id: UUID, valid_to: datetime, superseded_by: UUID) -> None:
        self.rows[fact_id] = self.rows[fact_id].closed(valid_to, superseded_by)

    async def list_for_owner(self, owner: str, include_history: bool = False) -> list[MemoryFact]:
        return [
            fact
            for fact in self.rows.values()
            if fact.owner == owner and (include_history or fact.is_current)
        ]

    async def delete_for_owner(self, owner: str) -> None:
        self.rows = {k: v for k, v in self.rows.items() if v.owner != owner}


def _ledger(repository: _InMemoryFacts) -> tuple[FactLedger, list[datetime]]:
    ticks = [START + timedelta(days=day) for day in range(10)]
    clock = iter(ticks)
    return FactLedger(repository, clock=lambda: next(clock)), ticks


@pytest.mark.asyncio
async def test_a_new_claim_is_current_from_now() -> None:
    repository = _InMemoryFacts()
    ledger, ticks = _ledger(repository)

    fact = await ledger.record(OWNER, "Senpai", "works at", "FPT", confidence=0.8)

    assert fact.is_current
    assert fact.valid_from == ticks[0]
    assert fact.confidence == 0.8
    assert await repository.list_for_owner(OWNER) == [fact]


@pytest.mark.asyncio
async def test_a_different_object_closes_the_old_fact_and_keeps_history() -> None:
    repository = _InMemoryFacts()
    ledger, ticks = _ledger(repository)
    old = await ledger.record(OWNER, "Senpai", "works at", "FPT")

    new = await ledger.record(OWNER, "Senpai", "works at", "Viettel", source_message_id=uuid4())

    history = {fact.fact_id: fact for fact in await repository.list_for_owner(OWNER, True)}
    assert history[old.fact_id].valid_to == new.valid_from == ticks[1]
    assert history[old.fact_id].superseded_by == new.fact_id
    assert history[old.fact_id].object == "FPT"
    assert history[new.fact_id].is_current
    assert await repository.list_for_owner(OWNER) == [new]


@pytest.mark.asyncio
async def test_the_same_object_changes_nothing() -> None:
    repository = _InMemoryFacts()
    ledger, _ = _ledger(repository)
    first = await ledger.record(OWNER, "Senpai", "Works At", "FPT")

    again = await ledger.record(OWNER, " senpai ", "works  at", "fpt")

    assert again == first
    assert len(repository.rows) == 1


@pytest.mark.asyncio
async def test_other_claims_and_other_owners_are_independent() -> None:
    repository = _InMemoryFacts()
    ledger, _ = _ledger(repository)
    await ledger.record(OWNER, "Senpai", "works at", "FPT")
    await ledger.record(OWNER, "Senpai", "lives in", "Hà Nội")
    await ledger.record(str(uuid4()), "Senpai", "works at", "Viettel")

    assert len(await repository.list_for_owner(OWNER)) == 2
    assert all(fact.is_current for fact in repository.rows.values())


@pytest.mark.asyncio
async def test_erasure_is_the_only_way_facts_leave() -> None:
    repository = _InMemoryFacts()
    ledger, _ = _ledger(repository)
    await ledger.record(OWNER, "Senpai", "works at", "FPT")
    await ledger.record(OWNER, "Senpai", "works at", "Viettel")
    assert len(await repository.list_for_owner(OWNER, True)) == 2

    await repository.delete_for_owner(OWNER)

    assert await repository.list_for_owner(OWNER, True) == []


@pytest.mark.asyncio
async def test_sql_repository_close_updates_in_place_and_erasure_deletes_by_owner() -> None:
    session = MagicMock()
    session.execute = AsyncMock()
    repository = SqlAlchemyMemoryFactRepository(session)

    await repository.close(uuid4(), START, uuid4())
    await repository.delete_for_owner(OWNER)

    close_sql, erase_sql = (str(call.args[0]) for call in session.execute.await_args_list)
    assert close_sql.startswith("UPDATE memory_facts SET valid_to")
    assert erase_sql.startswith("DELETE FROM memory_facts WHERE")
    assert "owner_principal" in erase_sql


@pytest.mark.asyncio
async def test_personal_data_purge_deletes_facts_by_owner() -> None:
    session = MagicMock()
    session.execute = AsyncMock()

    await SqlAlchemyPersonalDataPurge(session).delete_facts(OWNER)

    assert str(session.execute.await_args.args[0]).startswith("DELETE FROM memory_facts")
