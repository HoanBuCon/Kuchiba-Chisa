"""Reads one account's rows for export and keeps the export jobs (data:export_self).

Columns come from the model metadata: `info["export"] = False` drops a column and
`info["export"] = "own"` blanks an identifier that names somebody else.
"""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from itertools import groupby
from typing import Any

from sqlalchemy import ColumnElement, Table, literal, or_, select, text, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.security.memory_subject import guild_member_key
from app.domain.interfaces.personal_data_export import (
    DataExportJobView,
    DataExportState,
    ExportPage,
)
from app.domain.models.background_job import BackgroundJobStatus, BackgroundJobType
from app.infrastructure.database.models import Base, DurableBackgroundJobModel, User
from app.infrastructure.database.repositories.user_repository import default_username
from app.shared.utils.user_identity import normalize_user_id

PAGE_SIZE = 500
_DM_SCOPE = "DM"
_ADVISORY_LOCK_BITS = 63
_STATE_BY_STATUS = {
    BackgroundJobStatus.SUCCEEDED.value: DataExportState.READY,
    BackgroundJobStatus.DEAD_LETTER.value: DataExportState.FAILED,
}


class _Scope(StrEnum):
    """Which of the account's identifiers a section is selected by."""

    ACCOUNT = "account_id"
    ACCOUNT_REF = "account_id_text"
    USER = "owner_uuid"
    OWNER = "owner_text"
    DISCORD = "discord_id"


@dataclass(frozen=True)
class _Section:
    table: str
    scope: _Scope
    columns: tuple[str, ...]


_SECTIONS = (
    _Section("accounts", _Scope.ACCOUNT, ("id",)),
    _Section("account_identities", _Scope.ACCOUNT, ("account_id",)),
    _Section("auth_sessions", _Scope.ACCOUNT, ("account_id",)),
    _Section("account_tokens", _Scope.ACCOUNT, ("account_id",)),
    _Section("role_assignments", _Scope.ACCOUNT, ("account_id",)),
    _Section("admin_mfa_factors", _Scope.ACCOUNT, ("account_id",)),
    _Section("admin_recovery_codes", _Scope.ACCOUNT, ("account_id",)),
    _Section("admin_sessions", _Scope.ACCOUNT, ("account_id",)),
    _Section("admin_step_ups", _Scope.ACCOUNT, ("account_id",)),
    _Section("users", _Scope.USER, ("id",)),
    _Section("user_privacy_preferences", _Scope.USER, ("user_id",)),
    _Section("privacy_policy_audit_events", _Scope.USER, ("user_id",)),
    _Section("user_stats", _Scope.USER, ("user_id",)),
    _Section("emotion_state", _Scope.USER, ("user_id",)),
    _Section("emotional_states", _Scope.USER, ("user_id",)),
    _Section("affection_logs", _Scope.USER, ("user_id",)),
    _Section("conversations", _Scope.USER, ("user_id",)),
    _Section("messages", _Scope.USER, ("user_id",)),
    _Section("memory_metadata", _Scope.USER, ("user_id",)),
    _Section("core_memory", _Scope.OWNER, ("owner_principal",)),
    _Section("core_memory_consolidation", _Scope.OWNER, ("owner_principal",)),
    _Section("memory_facts", _Scope.OWNER, ("owner_principal",)),
    _Section("threads", _Scope.OWNER, ("owner_principal",)),
    _Section("thread_summaries", _Scope.OWNER, ("thread_id",)),
    _Section("thread_turns", _Scope.OWNER, ("thread_id",)),
    _Section("ingestion_sources", _Scope.ACCOUNT_REF, ("owner_id", "subject_id", "approved_by")),
    _Section("lore_parents", _Scope.ACCOUNT_REF, ("access_subject_id",)),
    _Section("discord_users", _Scope.DISCORD, ("discord_user_id",)),
    _Section("discord_interactions", _Scope.DISCORD, ("discord_user_id",)),
    _Section("guild_settings", _Scope.DISCORD, ("setup_by_user_id",)),
)
_THREAD_CHILDREN = frozenset({"thread_summaries", "thread_turns"})
_PER_THREAD = "thread_turns"
_ORDER = {_PER_THREAD: ("thread_id", "created_at", "id")}

Identifiers = dict[_Scope, list[Any]]


class SqlAlchemyPersonalDataReader:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def pages(self, account_id: uuid.UUID) -> AsyncIterator[ExportPage]:
        identifiers = await self._identifiers(account_id)
        own = {str(value) for values in identifiers.values() for value in values}
        for section in _SECTIONS:
            # Without a linked identity there is no Discord row that is provably theirs.
            if not identifiers[section.scope]:
                continue
            async for rows in self._rows(section, identifiers):
                for page in _split(section.table, rows):
                    yield ExportPage(page.part, [_redact(section.table, r, own) for r in page.rows])

    def exclusions(self) -> dict[str, str]:
        excluded: dict[str, str] = {}
        for table in Base.metadata.sorted_tables:
            if "export" in table.info:
                excluded[table.name] = table.info["export"]
                continue
            excluded |= {
                f"{table.name}.{column.name}": column.info["export_reason"]
                for column in table.columns
                if column.info.get("export") is False
            }
        return excluded

    async def _identifiers(self, account_id: uuid.UUID) -> Identifiers:
        discord_ids = await self._linked_discord_ids(account_id)
        keys = [str(account_id)]
        for discord_id in discord_ids:
            keys.append(discord_id)
            keys += [
                guild_member_key(scope, discord_id)
                for scope in await self._discord_scopes(discord_id)
                if scope != _DM_SCOPE
            ]
        owners = list(dict.fromkeys(normalize_user_id(key) for key in keys))
        return {
            _Scope.ACCOUNT: [account_id],
            _Scope.ACCOUNT_REF: [str(account_id)],
            _Scope.USER: owners,
            _Scope.OWNER: [str(owner) for owner in owners],
            _Scope.DISCORD: discord_ids,
        }

    async def _linked_discord_ids(self, account_id: uuid.UUID) -> list[str]:
        identities = Base.metadata.tables["account_identities"]
        result = await self.session.execute(
            select(identities.c.provider_subject).where(
                identities.c.account_id == account_id, identities.c.provider == "discord"
            )
        )
        return list(result.scalars().all())

    async def _discord_scopes(self, discord_id: str) -> list[str]:
        members = Base.metadata.tables["discord_users"]
        result = await self.session.execute(
            select(members.c.discord_guild_id).where(members.c.discord_user_id == discord_id)
        )
        return list(result.scalars().all())

    async def _rows(
        self, section: _Section, identifiers: Identifiers
    ) -> AsyncIterator[list[dict[str, Any]]]:
        """Keyset pages, so memory does not grow with the history."""
        table = Base.metadata.tables[section.table]
        order = _ORDER.get(section.table) or tuple(c.name for c in table.primary_key.columns)
        keys = [table.c[name] for name in order]
        columns = [c for c in table.columns if c.info.get("export") is not False]
        query = (
            select(*columns)
            .where(_criterion(table, section, identifiers))
            .order_by(*keys)
            .limit(PAGE_SIZE)
        )
        after: ColumnElement[bool] | None = None
        while True:
            statement = query if after is None else query.where(after)
            result = await self.session.execute(statement)
            rows = [dict(row) for row in result.mappings().all()]
            yield rows
            if len(rows) < PAGE_SIZE:
                return
            last = tuple_(*(literal(rows[-1][key.name], key.type) for key in keys))
            after = tuple_(*keys) > last


def _criterion(table: Table, section: _Section, identifiers: Identifiers) -> ColumnElement[bool]:
    values = identifiers[section.scope]
    if section.table in _THREAD_CHILDREN:
        threads = Base.metadata.tables["threads"]
        owned = select(threads.c.id).where(threads.c.owner_principal.in_(values))
        return table.c.thread_id.in_(owned)
    matches = or_(*(table.c[name].in_(values) for name in section.columns))
    if section.table == "lore_parents":
        return (table.c.access_scope == "user") & matches
    return matches


def _split(table: str, rows: list[dict[str, Any]]) -> list[ExportPage]:
    """Turns go to one file per thread; every other table is one file, even when empty."""
    if table != _PER_THREAD:
        return [ExportPage(table, rows)]
    grouped = groupby(rows, key=lambda row: row["thread_id"])
    return [ExportPage(f"threads/{thread_id}", list(turns)) for thread_id, turns in grouped]


def _redact(table: str, row: dict[str, Any], own: set[str]) -> dict[str, Any]:
    columns = Base.metadata.tables[table].c
    return {
        name: None if columns[name].info.get("export") == "own" and value not in own else value
        for name, value in row.items()
    }


class PostgresDataExportJobs:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def lock(self, account_id: uuid.UUID) -> None:
        digest = hashlib.sha256(f"data-export:{account_id}".encode()).digest()
        key = int.from_bytes(digest[:8], "big") >> (64 - _ADVISORY_LOCK_BITS)
        await self.session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": key})

    async def ensure_owner(self, account_id: uuid.UUID) -> None:
        await self.session.execute(
            insert(User)
            .values(id=account_id, username=default_username(account_id))
            .on_conflict_do_nothing(index_elements=[User.id])
        )

    async def recent(self, account_id: uuid.UUID, since: datetime) -> list[DataExportJobView]:
        rows = await self.session.scalars(
            self._exports(account_id)
            .where(DurableBackgroundJobModel.created_at >= since)
            .order_by(DurableBackgroundJobModel.created_at.desc())
        )
        return [_view(row) for row in rows]

    async def get(self, account_id: uuid.UUID, export_id: uuid.UUID) -> DataExportJobView | None:
        row = await self.session.scalar(
            self._exports(account_id).where(DurableBackgroundJobModel.id == export_id)
        )
        return _view(row) if row is not None else None

    @staticmethod
    def _exports(account_id: uuid.UUID):
        return select(DurableBackgroundJobModel).where(
            DurableBackgroundJobModel.job_type == BackgroundJobType.DATA_EXPORT.value,
            DurableBackgroundJobModel.principal_id == account_id,
        )


def _view(row: DurableBackgroundJobModel) -> DataExportJobView:
    state = _STATE_BY_STATUS.get(row.status, DataExportState.RUNNING)
    return DataExportJobView(row.id, state, row.created_at, row.completed_at)
