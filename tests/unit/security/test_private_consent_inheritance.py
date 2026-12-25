"""MEM-008, R-001: a Private channel with no choice of its own follows the guild's opt-out."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from admission_fakes import AllowAllAdmission
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.application.dependencies import get_chat_admission_control, get_memory_policy_service
from app.application.privacy import MemoryPolicyService
from app.application.security.memory_subject import memory_subject_uuid
from app.config.settings import settings
from app.domain.models.privacy import MemoryPrivacyPolicy
from app.domain.value_objects.principal import PrincipalContext
from app.infrastructure.database.engine import get_db_session
from app.infrastructure.database.repositories.privacy_preference import (
    SqlAlchemyPrivacyPreferenceRepository,
)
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


class Preferences:
    """The repository port in memory: a stored choice is the member's own, a mirror is not."""

    def __init__(self) -> None:
        self.own: dict = {}
        self.inherited: set = set()
        self.writes = 0

    async def get_memory_policy(self, user_id):
        if user_id in self.own:
            return self.own[user_id]
        if user_id in self.inherited:
            return MemoryPrivacyPolicy(long_term_memory_enabled=False)
        return MemoryPrivacyPolicy.member_default()

    async def set_memory_policy(self, user_id, *, enabled, retention_days, changed_at):
        self.writes += 1
        self.inherited.discard(user_id)
        self.own[user_id] = MemoryPrivacyPolicy(enabled, retention_days, changed_at)
        return self.own[user_id]

    async def has_own_choice(self, user_id):
        return user_id in self.own

    async def set_inherited_opt_out(self, user_id):
        self.writes += 1
        self.inherited.add(user_id)

    async def clear_inherited_choice(self, user_id):
        self.inherited.discard(user_id)


def _service(repo: Preferences) -> MemoryPolicyService:
    users = MagicMock()
    users.get_or_create_user = AsyncMock()
    conversations = MagicMock()
    conversations.get_image_ids_for_user = AsyncMock(return_value=[])
    return MemoryPolicyService(
        user_repo_factory=lambda _: users,
        conversation_repo_factory=lambda _: conversations,
        privacy_repo_factory=lambda _: repo,
        vector_store=MagicMock(delete_by_user=AsyncMock()),
        image_storage=MagicMock(),
    )


class World:
    def __init__(self, monkeypatch) -> None:
        monkeypatch.setattr(settings, "CHAT_V2_ENABLED", True)
        self.repo = Preferences()
        self.service = _service(self.repo)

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
    assert world.repo.own.keys() == {memory_subject_uuid(GUILD)}


def test_private_has_the_member_default_when_the_guild_never_chose(world) -> None:
    assert world.enabled(PRIVATE) is True


def test_private_follows_the_guild_back_on(world) -> None:
    world.choose(GUILD, False)
    assert world.enabled(PRIVATE) is False

    world.choose(GUILD, True)

    assert world.enabled(PRIVATE) is True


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
def test_dm_and_semi_private_reads_write_nothing(world, principal) -> None:
    assert world.enabled(principal) is True
    assert world.repo.writes == 0


@pytest.mark.asyncio
async def test_a_mirrored_opt_out_is_stored_without_an_audit_record() -> None:
    added: list = []
    session = SimpleNamespace(execute=AsyncMock(side_effect=added.append), add=MagicMock())

    await SqlAlchemyPrivacyPreferenceRepository(session).set_inherited_opt_out(
        memory_subject_uuid(PRIVATE)
    )

    # The audit trail is what marks a member's own choice, so a mirror must not write one.
    session.add.assert_not_called()
    assert "ON CONFLICT" in str(added[0])


@pytest.mark.asyncio
async def test_own_choice_is_read_from_the_audit_trail() -> None:
    session = SimpleNamespace(scalar=AsyncMock(return_value=datetime.now(UTC)))

    assert await SqlAlchemyPrivacyPreferenceRepository(session).has_own_choice(
        memory_subject_uuid(PRIVATE)
    )
    assert "privacy_policy_audit_events" in str(session.scalar.await_args.args[0])
