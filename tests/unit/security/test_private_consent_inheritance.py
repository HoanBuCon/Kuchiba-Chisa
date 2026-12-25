"""MEM-008, R-001: a Private channel with no choice of its own follows the guild's opt-out."""

from __future__ import annotations

from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, datetime
from importlib import import_module
from io import StringIO
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from admission_fakes import AllowAllAdmission
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql

from app.application.dependencies import get_chat_admission_control, get_memory_policy_service
from app.application.privacy import MemoryPolicyService
from app.application.security.memory_subject import memory_subject_uuid
from app.config.settings import settings
from app.domain.models.privacy import MemoryPrivacyPolicy
from app.domain.value_objects.principal import PrincipalContext
from app.infrastructure.background import job_handlers
from app.infrastructure.background.job_handlers import BackgroundTurnSourceReader
from app.infrastructure.background.memory_reflection_handler import (
    MemoryReflectionJobHandler,
    reflection_job,
)
from app.infrastructure.database.engine import get_db_session
from app.infrastructure.database.models.privacy import UserPrivacyPreferenceModel
from app.infrastructure.database.models.user import User
from app.infrastructure.database.repositories.user_repository import SqlAlchemyUserRepository
from app.interface.api.dependencies.security import get_current_principal
from app.interface.api.routes import chat
from tests.unit.v2_router_support import mount_v2

GUILD = PrincipalContext(
    subject_id="3001",
    tenant_id="1001",
    channel_id="2002",
    source="discord",
    kind="workload",
    scopes=frozenset({"chat:write"}),
    authentication="workload",
)
PRIVATE = replace(GUILD, channel_id="2001", memory_scope="2001")
DM = replace(GUILD, tenant_id=None)


class Store:
    """Both repository ports in memory: stored choices, and each scoped owner's parent."""

    def __init__(self) -> None:
        self.choices: dict = {}
        self.parents: dict = {}

    async def get_stored_policy(self, user_id):
        return self.choices.get(user_id)

    async def get_consent_parent(self, user_id):
        return self.parents.get(user_id)

    async def set_memory_policy(self, user_id, *, enabled, retention_days, changed_at):
        self.choices[user_id] = MemoryPrivacyPolicy(enabled, retention_days, changed_at)
        return self.choices[user_id]

    async def get_or_create_user(self, user_id):
        return None

    async def link_consent_parent(self, user_id, parent_id):
        self.parents.setdefault(user_id, parent_id)


def _service(store: Store) -> MemoryPolicyService:
    conversations = MagicMock()
    conversations.get_image_ids_for_user = AsyncMock(return_value=[])
    return MemoryPolicyService(
        user_repo_factory=lambda _: store,
        conversation_repo_factory=lambda _: conversations,
        privacy_repo_factory=lambda _: store,
        vector_store=MagicMock(delete_by_user=AsyncMock()),
        image_storage=MagicMock(),
    )


class World:
    def __init__(self, monkeypatch) -> None:
        monkeypatch.setattr(settings, "CHAT_V2_ENABLED", True)
        self.store = Store()
        self.service = _service(self.store)

    def client(self, principal: PrincipalContext) -> TestClient:
        app = FastAPI()
        mount_v2(app)
        app.include_router(chat.router, prefix="/api/v1")
        app.dependency_overrides[get_current_principal] = lambda: principal
        app.dependency_overrides[get_chat_admission_control] = AllowAllAdmission
        app.dependency_overrides[get_memory_policy_service] = lambda: self.service
        app.dependency_overrides[get_db_session] = lambda: SimpleNamespace(commit=AsyncMock())
        return TestClient(app)

    def enabled(self, principal: PrincipalContext, path: str = "/api/v2/me/preferences") -> bool:
        body = self.client(principal).get(path).json()
        return body["memory_enabled" if "v2" in path else "enabled"]

    def choose(self, principal: PrincipalContext, on: bool) -> None:
        # v1 lets a bot user turn memory on; it shares the consent service with v2.
        body = {"enabled": on, "retention_days": 30 if on else None}
        response = self.client(principal).put("/api/v1/chat/me/memory-consent", json=body)
        assert response.status_code == 200, response.text


@pytest.fixture
def world(monkeypatch) -> World:
    return World(monkeypatch)


@pytest.mark.parametrize("path", ["/api/v2/me/preferences", "/api/v1/chat/me/memory-consent"])
def test_private_inherits_the_guild_opt_out(world, path) -> None:
    world.choose(GUILD, False)

    assert world.enabled(PRIVATE, path) is False
    assert world.store.choices.keys() == {memory_subject_uuid(GUILD)}


def test_private_has_the_member_default_when_the_guild_never_chose(world) -> None:
    assert world.enabled(PRIVATE) is True


def test_private_follows_the_guild_back_on(world) -> None:
    world.choose(GUILD, False)
    assert world.enabled(PRIVATE) is False

    world.choose(GUILD, True)

    assert world.enabled(PRIVATE) is True


def test_private_returns_to_the_default_once_the_guild_setting_is_erased(world) -> None:
    world.choose(GUILD, False)
    assert world.enabled(PRIVATE) is False

    # Erasing the guild owner drops its preference row; the parent link stays behind.
    del world.store.choices[memory_subject_uuid(GUILD)]

    assert world.enabled(PRIVATE) is True
    assert world.enabled(GUILD) is True


def test_a_preference_row_is_erased_with_its_owner() -> None:
    (owner_key,) = UserPrivacyPreferenceModel.__table__.c.user_id.foreign_keys
    assert owner_key.ondelete == "CASCADE"


def test_a_private_opt_in_wins_over_the_guild_opt_out(world) -> None:
    world.choose(GUILD, False)
    world.choose(PRIVATE, True)

    assert world.enabled(PRIVATE) is True
    assert world.enabled(GUILD) is False


def test_a_private_opt_out_wins_over_the_guild_opt_in(world) -> None:
    world.choose(GUILD, True)
    world.choose(PRIVATE, False)

    assert world.enabled(PRIVATE) is False
    assert world.enabled(GUILD) is True


@pytest.mark.parametrize("principal", [GUILD, DM])
def test_dm_and_semi_private_owners_get_no_parent(world, principal) -> None:
    assert world.enabled(principal) is True
    assert world.store.parents == {}


def test_a_private_request_records_the_guild_owner_as_parent(world) -> None:
    world.enabled(PRIVATE)

    assert world.store.parents == {memory_subject_uuid(PRIVATE): memory_subject_uuid(GUILD)}


@pytest.mark.asyncio
async def test_reflection_skips_a_private_owner_as_soon_as_the_guild_turns_memory_off(
    world, monkeypatch
) -> None:
    world.enabled(PRIVATE)
    world.choose(GUILD, False)
    owner = memory_subject_uuid(PRIVATE)
    monkeypatch.setattr(
        job_handlers, "SqlAlchemyPrivacyPreferenceRepository", lambda session: world.store
    )

    @asynccontextmanager
    async def sessions():
        yield SimpleNamespace(scalar=AsyncMock(return_value=User(id=owner, username="member")))

    reflector = MagicMock(reflect=AsyncMock(return_value=True))
    handler = MemoryReflectionJobHandler(BackgroundTurnSourceReader(sessions), reflector)
    submission = reflection_job(owner, datetime.now(UTC))

    await handler.handle(
        SimpleNamespace(
            job_type=submission.job_type, payload=submission.payload, principal_id=owner
        )
    )

    reflector.reflect.assert_not_awaited()


@pytest.mark.asyncio
async def test_the_parent_link_is_written_once_and_never_replaced() -> None:
    session = SimpleNamespace(execute=AsyncMock())

    await SqlAlchemyUserRepository(session).link_consent_parent(
        memory_subject_uuid(PRIVATE), memory_subject_uuid(GUILD)
    )

    statement = str(session.execute.await_args.args[0].compile(dialect=postgresql.dialect()))
    assert "ON CONFLICT (id) DO UPDATE" in statement
    assert "users.consent_parent_id IS NULL" in statement


def test_the_migration_adds_and_removes_only_the_parent_column() -> None:
    revision = import_module(
        "alembic_migrations.versions.d8f2a4c6e1b3_add_consent_parent_to_users"
    )

    def sql(step) -> str:
        output = StringIO()
        context = MigrationContext.configure(
            dialect_name="postgresql", opts={"as_sql": True, "output_buffer": output}
        )
        with Operations.context(context):
            step()
        return " ".join(output.getvalue().split())

    assert revision.down_revision == "c5e7a9b1d3f6"
    assert sql(revision.upgrade) == "ALTER TABLE users ADD COLUMN consent_parent_id UUID;"
    assert sql(revision.downgrade) == "ALTER TABLE users DROP COLUMN consent_parent_id;"
