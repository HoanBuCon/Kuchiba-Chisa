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
    assert set(role_migration.BOT_TABLE_PRIVILEGES) == _bot_sql_tables()


def test_grants_are_table_level_and_never_broad(role_migration: ModuleType) -> None:
    statements = role_migration.table_grant_statements()

    assert statements[0].startswith("REVOKE ALL ON")
    for statement in statements[1:]:
        assert re.fullmatch(r"GRANT [A-Z, ]+ ON [a-z_]+ TO chisa_bot", statement)
        assert "ALL" not in statement
        assert "TRUNCATE" not in statement
    assert "guild_clear_cutoffs" in statements[0]


def test_upgrade_without_password_file_creates_a_nologin_role(
    role_migration: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("CHISA_BOT_DB_PASSWORD_FILE", raising=False)
    recorder = RecordingOp()
    monkeypatch.setattr(role_migration, "op", recorder)

    role_migration.upgrade()

    joined = "\n".join(recorder.statements)
    assert "CREATE ROLE chisa_bot NOLOGIN NOSUPERUSER" in joined
    assert "IF NOT EXISTS" in joined
    assert "LOGIN PASSWORD" not in joined
    assert "GRANT USAGE ON SEQUENCE" in joined


def test_upgrade_applies_the_secret_file_password_server_side(
    role_migration: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    secret = tmp_path / "chisa_bot_password"
    secret.write_text("pa:ss'word\n", encoding="utf-8")
    monkeypatch.setenv("CHISA_BOT_DB_PASSWORD_FILE", str(secret))
    bind = MagicMock()
    bind.execute.return_value.scalar_one.return_value = "ALTER ROLE chisa_bot LOGIN PASSWORD 'x'"
    recorder = RecordingOp(bind)
    monkeypatch.setattr(role_migration, "op", recorder)

    role_migration.upgrade()

    quoted, params = bind.execute.call_args.args
    assert "%L" in str(quoted)
    assert params == {"password": "pa:ss'word"}
    bind.exec_driver_sql.assert_called_once_with("ALTER ROLE chisa_bot LOGIN PASSWORD 'x'")
    assert all("pa:ss" not in statement for statement in recorder.statements)


def test_empty_password_file_is_treated_as_unset(
    role_migration: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    secret = tmp_path / "empty"
    secret.write_text("\n", encoding="utf-8")
    monkeypatch.setenv("CHISA_BOT_DB_PASSWORD_FILE", str(secret))

    assert role_migration.read_login_password() is None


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
    assert discord_interactions.c.user_message.nullable is True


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
