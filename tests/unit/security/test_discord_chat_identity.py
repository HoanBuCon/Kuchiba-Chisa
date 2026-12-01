"""A bot chat turn is resolved by the Discord user id it carries, not a bot-made id (IAM-009)."""

from __future__ import annotations

import uuid

import pytest
from authz_fakes import NOW, FakeRepo, MemoryCache, RecordingAudit
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.application.dependencies import get_authz_service
from app.application.security.authorization import AuthorizationError, AuthorizationPolicy
from app.application.security.authz_service import AuthzService
from app.domain.models.rbac import Role, RoleAssignment
from app.domain.models.thread import channel_thread_id
from app.domain.value_objects.principal import PrincipalContext
from app.infrastructure.database.engine import get_db_session
from app.interface.api.dependencies.security import get_current_principal
from app.interface.api.routes import chat_v2

LINKED_DISCORD_ID = "300000000000000001"
UNLINKED_DISCORD_ID = "300000000000000002"
ACCOUNT_ID = uuid.uuid4()
GUILD_ID = "400000000000000001"
CHANNEL_ID = "500000000000000001"


def _bot(subject_id: str, channel_id: str = CHANNEL_ID) -> PrincipalContext:
    return PrincipalContext(
        subject_id=subject_id,
        tenant_id=GUILD_ID,
        channel_id=channel_id,
        source="discord",
        kind="workload",
        scopes=frozenset({"chat:write", "chat:clear"}),
        authentication="workload",
    )


class _RecordingTurns:
    def __init__(self) -> None:
        self.requests = []

    async def run(self, request):
        self.requests.append(request)
        return
        yield


class _Runtime:
    def __init__(self) -> None:
        self.turns = _RecordingTurns()


def _repo(role: Role) -> FakeRepo:
    repo = FakeRepo()
    repo.identities[("discord", LINKED_DISCORD_ID)] = ACCOUNT_ID
    repo.assignments.append(
        RoleAssignment(
            account_id=ACCOUNT_ID,
            role=role,
            granted_by=str(uuid.uuid4()),
            granted_at=NOW,
            reason="test",
        )
    )
    return repo


@pytest.fixture
def runtime(monkeypatch) -> _Runtime:
    value = _Runtime()

    async def get_runtime():
        return value

    async def admitted(admission, principal, http_request=None):
        return None

    monkeypatch.setattr(chat_v2, "get_chat_turn_runtime", get_runtime)
    monkeypatch.setattr(chat_v2, "admit_chat", admitted)
    monkeypatch.setattr(chat_v2.settings, "CHAT_V2_ENABLED", True)
    return value


def _turn_as(subject_id: str, role: Role = Role.CHIA_CON, channel_id: str = CHANNEL_ID) -> None:
    service = AuthzService(
        repo_factory=lambda session: _repo(role),
        cache=MemoryCache(),
        audit=RecordingAudit(),
        clock=lambda: NOW,
    )
    app = FastAPI()
    app.include_router(chat_v2.router, prefix="/api/v2")
    app.dependency_overrides[get_current_principal] = lambda: _bot(subject_id, channel_id)
    app.dependency_overrides[get_authz_service] = lambda: service
    app.dependency_overrides[get_db_session] = lambda: None
    body = {"message": "hi", "turn_id": str(uuid.uuid4())}
    response = TestClient(app).post("/api/v2/chat/turns", json=body)
    assert response.status_code == 200


def test_linked_chia_con_discord_user_may_use_agentic_on_a_chat_turn(runtime) -> None:
    _turn_as(LINKED_DISCORD_ID, Role.CHIA_CON)

    assert runtime.turns.requests[0].can_use_agentic is True


def test_linked_member_discord_user_is_clamped_to_advanced(runtime) -> None:
    _turn_as(LINKED_DISCORD_ID, Role.MEMBER)

    assert runtime.turns.requests[0].can_use_agentic is False


def test_unlinked_discord_user_is_a_guest_without_agentic(runtime) -> None:
    _turn_as(UNLINKED_DISCORD_ID)

    assert runtime.turns.requests[0].can_use_agentic is False


def test_a_bot_made_id_gets_no_account_authority(runtime) -> None:
    _turn_as(str(uuid.uuid4()))

    assert runtime.turns.requests[0].can_use_agentic is False


def test_linked_user_owns_threads_as_the_discord_user_not_the_account(runtime) -> None:
    _turn_as(LINKED_DISCORD_ID)

    request = runtime.turns.requests[0]
    discord_owner = chat_v2.normalize_user_id_str(LINKED_DISCORD_ID)
    assert request.owner == discord_owner
    assert request.owner != str(ACCOUNT_ID)
    assert request.channel_thread_id == channel_thread_id(discord_owner, GUILD_ID, CHANNEL_ID)


def test_guild_channel_threads_are_per_speaker_so_nobody_reads_another_thread(runtime) -> None:
    _turn_as(LINKED_DISCORD_ID)
    _turn_as(UNLINKED_DISCORD_ID)

    linked, unlinked = runtime.turns.requests
    assert linked.owner != unlinked.owner
    assert linked.channel_thread_id != unlinked.channel_thread_id


def test_a_dm_stays_one_thread_per_user_across_turns(runtime) -> None:
    _turn_as(LINKED_DISCORD_ID, channel_id="dm-1")
    _turn_as(LINKED_DISCORD_ID, channel_id="dm-1")

    first, second = runtime.turns.requests
    assert first.channel_thread_id == second.channel_thread_id


def test_clear_is_allowed_only_for_the_callers_own_discord_id() -> None:
    principal = _bot(LINKED_DISCORD_ID)

    AuthorizationPolicy.require_subject_access(
        principal, LINKED_DISCORD_ID, own_scope="chat:clear", elevated_scope="chat:clear:any"
    )
    with pytest.raises(AuthorizationError):
        AuthorizationPolicy.require_subject_access(
            principal, UNLINKED_DISCORD_ID, own_scope="chat:clear", elevated_scope="chat:clear:any"
        )
