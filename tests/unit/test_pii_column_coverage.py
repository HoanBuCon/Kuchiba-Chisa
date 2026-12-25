"""Every column marked as personal data must be reachable by erasure and export (STD-DATA-004).

Erasure coverage is read from the DELETE statements the real use case and repositories issue,
plus the database cascades, so there is no table list to keep in step with the code.
"""

from __future__ import annotations

import re
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, Mock

import pytest
from sqlalchemy.sql.dml import Delete

from app.application.security.memory_subject import memory_subject
from app.application.usecases.clear_user_memory import ClearUserMemoryUseCase
from app.domain.value_objects.principal import PrincipalContext
from app.infrastructure.database.models import Base
from app.infrastructure.database.repositories.conversation_repository import (
    SqlAlchemyConversationRepository,
)
from app.infrastructure.database.repositories.core_memory_store import SqlAlchemyPersonalDataPurge
from app.infrastructure.database.repositories.emotion_repository import (
    SqlAlchemyEmotionRepository,
)
from app.infrastructure.database.repositories.erasure_job_repository import ErasureJobRepository
from app.infrastructure.database.repositories.user_repository import SqlAlchemyUserRepository

DISCORD_SRC = Path(__file__).resolve().parents[2] / "discord" / "src"
# Tables only the Node adapter erases: per user on `/clear` self, per guild on `/clear` all.
ADAPTER_SELF_ERASURE = DISCORD_SRC / "repositories" / "interactionRepository.js"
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

_NO_ACCOUNT_ERASURE = "S2-037: no workflow deletes an account, so nothing cascades to this table"
KNOWN_GAPS = {
    "accounts": _NO_ACCOUNT_ERASURE,
    "account_identities": _NO_ACCOUNT_ERASURE,
    "account_tokens": _NO_ACCOUNT_ERASURE,
    "auth_sessions": _NO_ACCOUNT_ERASURE,
    "admin_mfa_factors": _NO_ACCOUNT_ERASURE,
    "admin_recovery_codes": _NO_ACCOUNT_ERASURE,
    "admin_sessions": _NO_ACCOUNT_ERASURE,
    "role_assignments": _NO_ACCOUNT_ERASURE,
    "discord_users": "S2-037: `/clear` self keeps the member's Discord names (only guild clear)",
    "guild_settings": "S2-037: no erasure removes setup_by_user_id",
    "ingestion_sources": "S2-037: no erasure removes owner_id, subject_id or approved_by",
}

NOT_EXPORTED = {
    "accounts.password_hash": "credential verifier",
    "account_tokens.token_hash": "credential verifier",
    "auth_sessions.token_hash": "credential verifier",
    "admin_sessions.token_hash": "credential verifier",
    "admin_sessions.csrf_hash": "credential verifier",
    "admin_mfa_factors.secret_sealed": "TOTP secret",
    "admin_recovery_codes.code_digest": "recovery credential",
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


async def _core_deletes(owner: str) -> list[Delete]:
    """Runs user erasure over the real repositories and records what it deletes."""
    result = MagicMock()
    result.scalars.return_value = []
    session = AsyncMock()
    session.add = Mock()
    session.execute.return_value = result
    use_case = ClearUserMemoryUseCase(
        uow_factory=lambda _: _UnitOfWork(),
        user_repo_factory=SqlAlchemyUserRepository,
        emotion_repo_factory=SqlAlchemyEmotionRepository,
        conv_repo_factory=SqlAlchemyConversationRepository,
        erasure_repo_factory=ErasureJobRepository,
        vector_store=AsyncMock(),
        personal_data_factory=SqlAlchemyPersonalDataPurge,
    )
    outcome = await use_case.execute(session, owner)
    assert outcome["status"] == "completed"
    statements = [call.args[0] for call in session.execute.await_args_list]
    return [statement for statement in statements if isinstance(statement, Delete)]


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


def _with_gap_marks(tables: list[str]) -> list:
    return [
        pytest.param(table, marks=pytest.mark.xfail(strict=True, reason=KNOWN_GAPS[table]))
        if table in KNOWN_GAPS
        else table
        for table in tables
    ]


def test_exemptions_name_marked_columns() -> None:
    assert set(KNOWN_GAPS) | set(RETAINED) <= set(PII_TABLES)
    assert set(NOT_EXPORTED) <= PII_COLUMNS


@pytest.mark.asyncio
async def test_core_user_erasure_is_scoped_to_the_member() -> None:
    owner = _member_owner()
    deletes = await _core_deletes(owner)
    assert deletes
    for statement in deletes:
        bound = {str(value) for value in statement.compile().params.values()}
        assert bound == {owner}, statement.table.name


@pytest.mark.asyncio
@pytest.mark.parametrize("table", _with_gap_marks(PII_TABLES))
async def test_user_erasure_covers_pii_table(table: str) -> None:
    core = {statement.table.name for statement in await _core_deletes(_member_owner())}
    erased = _with_cascades(core | _adapter_tables(ADAPTER_SELF_ERASURE, "core_user_id"))
    if table in RETAINED:
        assert table not in erased, f"{table} is erased now; drop its retention exemption"
    else:
        assert table in erased


def test_guild_erasure_removes_the_adapter_tables() -> None:
    removed = _adapter_tables(ADAPTER_GUILD_ERASURE, "discord_guild_id")
    removed |= _adapter_tables(ADAPTER_GUILD_ERASURE, "core_user_id")
    assert {"discord_interactions", "discord_users"} <= removed


@pytest.mark.xfail(
    strict=True,
    reason="S2-037: the data:export_self permission has no implementation, so nothing is exported",
)
def test_export_covers_every_pii_column() -> None:
    # TODO(S2-037): read the export service's column list here once an export exists.
    exported: set[str] = set()
    assert PII_COLUMNS - set(NOT_EXPORTED) <= exported
