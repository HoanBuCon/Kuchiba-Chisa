"""Least-privilege Discord role, nullable user_message and interaction retention (SEC-2, SEC-3)."""

from __future__ import annotations

import importlib.util
import re
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
import yaml
from sqlalchemy.dialects import postgresql

from app.infrastructure.background.discord_interaction_retention import (
    PostgresDiscordInteractionPurger,
)
from app.infrastructure.database.models.owned_schema import discord_interactions
from app.ops import ensure_db_roles

ROOT = Path(__file__).resolve().parents[2]
VERSIONS = ROOT / "alembic_migrations" / "versions"
BOT_SOURCE = ROOT / "discord" / "src"
SQL_TABLE_REFERENCE = re.compile(
    r"\b(?:FROM|INTO|UPDATE|JOIN)\s+([a-z_]+)\b", re.IGNORECASE
)


def _load(name: str) -> ModuleType:
    path = next(VERSIONS.glob(f"{name}_*.py"))
    spec = importlib.util.spec_from_file_location(f"migration_{name}", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class RecordingOp:
    def __init__(self, bind: Any = None) -> None:
        self.statements: list[str] = []
        self._bind = bind

    def execute(self, statement: str) -> None:
        self.statements.append(statement)

    def get_bind(self) -> Any:
        return self._bind


@pytest.fixture
def role_migration() -> ModuleType:
    return _load("c5e7a9b1d3f6")


def _bot_sql_tables() -> set[str]:
    tables: set[str] = set()
    for source in BOT_SOURCE.rglob("*.js"):
        for match in SQL_TABLE_REFERENCE.finditer(source.read_text(encoding="utf-8")):
            tables.add(match.group(1).lower())
    return tables & {
        "discord_users",
        "guild_settings",
        "guild_clear_cutoffs",
        "discord_interactions",
        "accounts",
        "auth_sessions",
        "thread_turns",
    }


def test_grants_cover_exactly_the_tables_the_bot_queries(role_migration: ModuleType) -> None:
    # An image without the bot sources would compare against nothing and hide drift.
    assert any(BOT_SOURCE.rglob("*.js")), f"bot sources missing at {BOT_SOURCE}"
    assert set(role_migration.BOT_TABLE_PRIVILEGES) == _bot_sql_tables()


def test_grants_are_table_level_and_never_broad(role_migration: ModuleType) -> None:
    statements = role_migration.table_grant_statements()

    assert statements[0].startswith("REVOKE ALL ON")
    for statement in statements[1:]:
        assert re.fullmatch(r"GRANT [A-Z, ]+ ON [a-z_]+ TO chisa_bot", statement)
        assert "ALL" not in statement
        assert "TRUNCATE" not in statement
    assert "guild_clear_cutoffs" in statements[0]


def test_migration_creates_a_nologin_role_and_reads_no_secret(
    role_migration: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    secret = tmp_path / "pw"
    secret.write_text("hunter2-secret", encoding="utf-8")
    monkeypatch.setenv("CHISA_BOT_DB_PASSWORD_FILE", str(secret))
    recorder = RecordingOp()
    monkeypatch.setattr(role_migration, "op", recorder)

    role_migration.upgrade()

    joined = "\n".join(recorder.statements)
    assert "CREATE ROLE chisa_bot NOLOGIN NOSUPERUSER" in joined
    assert "IF NOT EXISTS" in joined
    assert "GRANT USAGE ON SEQUENCE" in joined
    assert "PASSWORD" not in joined.upper()
    assert "hunter2" not in joined
    source = (next(VERSIONS.glob("c5e7a9b1d3f6_*.py"))).read_text(encoding="utf-8")
    assert "environ" not in source


def test_role_name_matches_between_migration_and_provisioning(role_migration: ModuleType) -> None:
    assert ensure_db_roles.BOT_ROLE == role_migration.BOT_ROLE


class FakeSession:
    def __init__(self, store: list[str]) -> None:
        self._store = store
        self.committed = False

    async def __aenter__(self) -> FakeSession:
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    async def execute(self, statement: Any, params: dict[str, str]) -> Any:
        self._store.append(f"build:{params['password']}")
        result = MagicMock()
        password = params["password"]
        result.scalar_one.return_value = f"ALTER ROLE chisa_bot LOGIN PASSWORD '{password}'"
        return result

    async def connection(self) -> Any:
        connection = MagicMock()

        async def exec_driver_sql(sql: str) -> None:
            self._store.append(sql)

        connection.exec_driver_sql = exec_driver_sql
        return connection

    async def commit(self) -> None:
        self.committed = True


async def test_provisioning_sets_login_only_when_a_secret_is_present(tmp_path: Path) -> None:
    secret = tmp_path / "chisa_bot_password"
    secret.write_text("pa:ss'word\n", encoding="utf-8")
    executed: list[str] = []

    enabled = await ensure_db_roles.ensure_bot_role_login(
        lambda: FakeSession(executed), str(secret)
    )

    assert enabled is True
    assert executed == [
        "build:pa:ss'word",
        "ALTER ROLE chisa_bot LOGIN PASSWORD 'pa:ss'word'",
    ]


async def test_provisioning_is_idempotent_and_follows_rotation(tmp_path: Path) -> None:
    secret = tmp_path / "chisa_bot_password"
    executed: list[str] = []
    secret.write_text("first", encoding="utf-8")
    await ensure_db_roles.ensure_bot_role_login(lambda: FakeSession(executed), str(secret))
    await ensure_db_roles.ensure_bot_role_login(lambda: FakeSession(executed), str(secret))
    secret.write_text("second", encoding="utf-8")
    await ensure_db_roles.ensure_bot_role_login(lambda: FakeSession(executed), str(secret))

    alters = [sql for sql in executed if sql.startswith("ALTER ROLE")]
    assert [sql.split("'")[1] for sql in alters] == ["first", "first", "second"]


@pytest.mark.parametrize("content", [None, "", "\n"])
async def test_missing_or_empty_secret_leaves_the_role_nologin(
    tmp_path: Path, content: str | None
) -> None:
    executed: list[str] = []
    path = None
    if content is not None:
        file = tmp_path / "pw"
        file.write_text(content, encoding="utf-8")
        path = str(file)

    enabled = await ensure_db_roles.ensure_bot_role_login(lambda: FakeSession(executed), path)

    assert enabled is False
    assert executed == []


async def test_provisioning_logs_never_contain_the_password(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    secret = tmp_path / "pw"
    secret.write_text("hunter2-secret", encoding="utf-8")
    log = MagicMock()
    monkeypatch.setattr(ensure_db_roles, "log", log)

    await ensure_db_roles.ensure_bot_role_login(lambda: FakeSession([]), str(secret))
    await ensure_db_roles.ensure_bot_role_login(lambda: FakeSession([]), None)

    assert "hunter2" not in repr(log.mock_calls)


def test_migration_chain_is_linear_and_ordered() -> None:
    nullable = _load("b4d6f8a0c2e5")
    role = _load("c5e7a9b1d3f6")

    assert nullable.down_revision == "d2b8f4a61e57"
    assert role.down_revision == nullable.revision


def test_user_message_expand_step_keeps_the_column_but_allows_null(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    migration = _load("b4d6f8a0c2e5")
    recorder = RecordingOp()
    monkeypatch.setattr(migration, "op", recorder)

    migration.upgrade()

    assert recorder.statements == [
        "ALTER TABLE discord_interactions ALTER COLUMN user_message DROP NOT NULL"
    ]


def test_message_columns_contract_step_drops_them_and_indexes_the_guild(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    migration = _load("2034836386be")
    recorder = MagicMock()
    monkeypatch.setattr(migration, "op", recorder)

    migration.upgrade()

    assert [step[0] for step in recorder.mock_calls] == [
        "create_index",
        "drop_column",
        "drop_column",
    ]
    assert not {"user_message", "assistant_message"} & set(discord_interactions.c.keys())
    assert "idx_discord_interactions_guild_id" in {i.name for i in discord_interactions.indexes}


def test_compose_runs_the_bot_as_chisa_bot_with_its_own_secret() -> None:
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    discord = compose["services"]["discord"]
    command = " ".join(discord["command"])

    assert discord["secrets"] == ["chisa_bot_password"]
    assert "postgresql://chisa_bot:" in command
    assert "postgres_password" not in command
    assert discord["environment"]["DATABASE_SSL_MODE"] == "disable"
    migrate = compose["services"]["migrate"]
    assert "chisa_bot_password" in migrate["secrets"]
    assert migrate["environment"]["CHISA_BOT_DB_PASSWORD_FILE"] == "/run/secrets/chisa_bot_password"
    steps = " ".join(migrate["command"])
    assert steps.index("alembic upgrade head") < steps.index("app.ops.ensure_db_roles")
    assert steps.index("app.ops.ensure_db_roles") < steps.index("alembic current")


async def test_purger_deletes_only_rows_older_than_the_cutoff_in_a_bounded_batch() -> None:
    session = AsyncMock()
    session.execute.return_value.rowcount = 3
    factory = MagicMock()
    factory.return_value.__aenter__.return_value = session

    removed = await PostgresDiscordInteractionPurger(factory).purge_batch(
        datetime(2026, 11, 1, tzinfo=UTC), 200
    )

    assert removed == 3
    statement = session.execute.await_args.args[0]
    compiled = str(statement.compile(dialect=postgresql.dialect()))
    assert compiled.startswith("DELETE FROM discord_interactions")
    assert "created_at <" in compiled
    assert "LIMIT" in compiled
    assert "FOR UPDATE SKIP LOCKED" in compiled
    session.commit.assert_awaited_once()
