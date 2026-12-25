"""Every column marked as personal data must be reachable by erasure and export (STD-DATA-004).

Erasure coverage is read from the DELETE statements the real use case and repositories issue,
plus the database cascades, so there is no table list to keep in step with the code.
A row that must survive counts when UPDATEs overwrite every personal column it has.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, Mock

import pytest
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.dml import Delete, Update

from app.application.security.memory_subject import memory_subject, memory_subject_uuid
from app.application.usecases.clear_user_memory import ClearUserMemoryUseCase
from app.application.usecases.erase_account import EraseAccountUseCase
from app.domain.models.ingestion_source import ERASED_SUBJECT
from app.domain.value_objects.principal import PrincipalContext
from app.infrastructure.database.models import Base
from app.infrastructure.database.repositories.account_erasure import SqlAlchemyAccountErasure
from app.infrastructure.database.repositories.conversation_repository import (
    SqlAlchemyConversationRepository,
)
from app.infrastructure.database.repositories.core_memory_store import SqlAlchemyPersonalDataPurge
from app.infrastructure.database.repositories.emotion_repository import (
    SqlAlchemyEmotionRepository,
)
from app.infrastructure.database.repositories.erasure_job_repository import ErasureJobRepository
from app.infrastructure.database.repositories.user_repository import SqlAlchemyUserRepository
from tests.unit.export_support import recorded_selects

DISCORD_SRC = Path(__file__).resolve().parents[2] / "discord" / "src"
# Tables only the Node adapter erases: per user on `/clear` self, per guild on `/clear` all.
ADAPTER_SELF_ERASURE = tuple(
    DISCORD_SRC / "repositories" / f"{name}Repository.js"
    for name in ("discordUser", "guildSettings", "interaction")
)
ADAPTER_GUILD_ERASURE = DISCORD_SRC / "security" / "guildErasure.js"

PII_COLUMNS = {
    f"{table.name}.{column.name}"
    for table in Base.metadata.tables.values()
    for column in table.columns
    if column.info.get("pii")
}
PII_TABLES = sorted({name.split(".")[0] for name in PII_COLUMNS})

RETAINED = {
    "admin_audit_events": "append-only hash chain (SEC-ADM-007, SEC-DATA-003)",
    "erasure_jobs": "pseudonymous evidence that an erasure ran",
    "ingestion_source_audit_events": "append-only source governance audit",
}


class _UnitOfWork:
    async def __aenter__(self) -> _UnitOfWork:
        return self

    async def __aexit__(self, exc_type, exc_value, traceback) -> None:
        return None


def _member_owner() -> str:
    return memory_subject(
        PrincipalContext(
            subject_id="member-1",
            tenant_id="guild-1",
            channel_id="channel-1",
            source="discord",
            kind="workload",
            scopes=frozenset(),
            authentication="workload",
            memory_scope="channel-1",
        )
    )


def _web_principal(account_id: uuid.UUID) -> PrincipalContext:
    return PrincipalContext(
        subject_id=str(account_id),
        tenant_id=None,
        channel_id=None,
        source="web",
        kind="user",
        scopes=frozenset(),
        authentication="session",
    )


def _clear_user_memory() -> ClearUserMemoryUseCase:
    return ClearUserMemoryUseCase(
        uow_factory=lambda _: _UnitOfWork(),
        user_repo_factory=SqlAlchemyUserRepository,
        emotion_repo_factory=SqlAlchemyEmotionRepository,
        conv_repo_factory=SqlAlchemyConversationRepository,
        erasure_repo_factory=ErasureJobRepository,
        vector_store=AsyncMock(),
        personal_data_factory=SqlAlchemyPersonalDataPurge,
    )


async def _recorded_writes(
    run: Callable[[AsyncSession], Awaitable[dict]],
) -> list[Delete | Update]:
    """Runs one erasure over the real repositories and records what it writes."""
    result = MagicMock()
    result.scalars.return_value = []
    session = AsyncMock()
    session.add = Mock()
    session.get.return_value = None
    session.execute.return_value = result
    outcome = await run(session)
    assert outcome["status"] == "completed"
    statements = [call.args[0] for call in session.execute.await_args_list]
    return [statement for statement in statements if isinstance(statement, Delete | Update)]


async def _member_writes(owner: str) -> list[Delete | Update]:
    return await _recorded_writes(lambda session: _clear_user_memory().execute(session, owner))


async def _account_writes(account_id: uuid.UUID) -> list[Delete | Update]:
    use_case = EraseAccountUseCase(
        uow_factory=lambda _: _UnitOfWork(),
        clear_user_memory=_clear_user_memory(),
        account_erasure_factory=SqlAlchemyAccountErasure,
        erasure_repo_factory=ErasureJobRepository,
        vector_store=AsyncMock(),
        export_files=Mock(),
    )
    return await _recorded_writes(lambda session: use_case.execute(session, account_id))


def _bound(statement: Delete | Update) -> set[str]:
    return {str(value) for value in statement.compile().params.values() if value}


def _core_cleared_columns(statements: list[Delete | Update]) -> set[str]:
    return {
        f"{statement.table.name}.{column}"
        for statement in statements
        if isinstance(statement, Update)
        for column in re.findall(r"(\w+)=:", str(statement).split(" WHERE ")[0])
    }


def _adapter_cleared_columns(source: Path, selector: str = "core_user_id") -> set[str]:
    """Columns the adapter nulls in an UPDATE that selects rows by them or by ``selector``."""
    cleared: set[str] = set()
    updates = r"UPDATE (\w+)\s+SET ([^`']*?)\s+WHERE ([^`']*)"
    for table, assignments, condition in re.findall(updates, source.read_text("utf-8")):
        columns = set(re.findall(r"(\w+) = NULL", assignments))
        if any(re.search(rf"\b{column}\b", condition) for column in columns | {selector}):
            cleared |= {f"{table}.{column}" for column in columns}
    return cleared


def _adapter_tables(source: Path, column: str) -> set[str]:
    return set(re.findall(rf"DELETE FROM (\w+) WHERE {column}\b", source.read_text("utf-8")))


def _with_cascades(deleted: set[str]) -> set[str]:
    erased = set(deleted)
    while True:
        cascaded = {
            table.name
            for table in Base.metadata.tables.values()
            for key in table.foreign_keys
            if key.ondelete == "CASCADE" and key.column.table.name in erased
        }
        if cascaded <= erased:
            return erased
        erased |= cascaded


def test_exemptions_name_marked_columns() -> None:
    assert set(RETAINED) <= set(PII_TABLES)


@pytest.mark.asyncio
async def test_core_user_erasure_is_scoped_to_the_member() -> None:
    owner = _member_owner()
    statements = await _member_writes(owner)
    assert statements
    for statement in statements:
        bound = _bound(statement)
        allowed = {owner, ERASED_SUBJECT} if isinstance(statement, Update) else {owner}
        assert owner in bound <= allowed, statement.table.name


@pytest.mark.asyncio
async def test_account_erasure_is_scoped_to_the_account() -> None:
    account_id = uuid.uuid4()
    principal = _web_principal(account_id)
    keys = {str(account_id), memory_subject(principal), str(memory_subject_uuid(principal))}
    # Fixed column states the private-lore and source statements name; they identify nobody.
    states = {"user", "disabled"}
    statements = await _account_writes(account_id)
    assert statements
    for statement in statements:
        bound = _bound(statement)
        assert bound & keys, statement.table.name
        assert bound <= keys | states | {ERASED_SUBJECT}, statement.table.name


@pytest.mark.asyncio
@pytest.mark.parametrize("table", PII_TABLES)
async def test_user_erasure_covers_pii_table(table: str) -> None:
    statements = await _member_writes(_member_owner())
    statements += await _account_writes(uuid.uuid4())
    deleted = {statement.table.name for statement in statements if isinstance(statement, Delete)}
    cleared = _core_cleared_columns(statements)
    for source in ADAPTER_SELF_ERASURE:
        deleted |= _adapter_tables(source, "core_user_id")
        cleared |= _adapter_cleared_columns(source)
    personal = {name for name in PII_COLUMNS if name.startswith(f"{table}.")}
    erased = table in _with_cascades(deleted) or personal <= cleared
    if table in RETAINED:
        assert not erased, f"{table} is erased now; drop its retention exemption"
    else:
        assert erased, sorted(personal - cleared)


def test_guild_erasure_removes_the_adapter_tables() -> None:
    removed = _adapter_tables(ADAPTER_GUILD_ERASURE, "discord_guild_id")
    removed |= _adapter_tables(ADAPTER_GUILD_ERASURE, "core_user_id")
    assert {"discord_interactions", "discord_users"} <= removed
    cleared = _adapter_cleared_columns(ADAPTER_GUILD_ERASURE, "discord_guild_id")
    assert "guild_settings.setup_by_user_id" in cleared


def _never_exported() -> set[str]:
    """Columns the models mark as never exported, alone or with their whole table."""
    return {
        f"{table.name}.{column.name}"
        for table in Base.metadata.tables.values()
        for column in table.columns
        if "export" in table.info or column.info.get("export") is False
    }


def test_export_exclusions_state_a_reason() -> None:
    for table in Base.metadata.tables.values():
        assert table.info.get("export", "reason").strip()
        for column in table.columns:
            if column.info.get("export") is False:
                assert column.info.get("export_reason"), f"{table.name}.{column.name}"


@pytest.mark.asyncio
async def test_export_covers_every_pii_column() -> None:
    selected = {
        f"{column.table.name}.{column.name}"
        for statement in await recorded_selects()
        for column in statement.selected_columns
    }
    assert PII_COLUMNS - _never_exported() <= selected
    assert not selected & _never_exported()
