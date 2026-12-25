"""A bot chat turn is resolved by the Discord user id it carries, not a bot-made id (IAM-009)."""

from __future__ import annotations

import uuid

import pytest
from admission_fakes import AllowAllAdmission
from authz_fakes import NOW, FakeRepo, MemoryCache, RecordingAudit
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.application.dependencies import get_authz_service, get_chat_admission_control
from app.application.security.authorization import AuthorizationError, AuthorizationPolicy
from app.application.security.authz_service import AuthzService
from app.application.security.memory_subject import memory_subject, memory_subject_uuid
from app.config.settings import settings
from app.domain.models.rbac import Role, RoleAssignment
from app.domain.models.thread import channel_thread_id
from app.domain.value_objects.principal import PrincipalContext
from app.infrastructure.database.engine import get_db_session
from app.interface.api.dependencies.security import get_current_principal
from app.interface.api.routes.v2 import turns as turns_router
from app.shared.utils.user_identity import normalize_user_id, normalize_user_id_str
from tests.unit.v2_router_support import mount_v2, use_runtime

LINKED_DISCORD_ID = "3001"
UNLINKED_DISCORD_ID = "3002"
ACCOUNT_ID = uuid.uuid4()
GUILD_ID = "4001"
CHANNEL_ID = "5001"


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


class _NoCeilings:
    async def get(self, guild_id, channel_id):
        return None


class _Runtime:
    def __init__(self) -> None:
        self.turns = _RecordingTurns()
        self.channel_ceilings = _NoCeilings()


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

    use_runtime(monkeypatch, get_runtime)
    monkeypatch.setattr(turns_router, "admit_chat", admitted)
    monkeypatch.setattr(settings, "CHAT_V2_ENABLED", True)
    return value


def _turn_as(subject_id: str, role: Role = Role.CHIA_CON, channel_id: str = CHANNEL_ID) -> None:
    service = AuthzService(
        repo_factory=lambda session: _repo(role),
        cache=MemoryCache(),
        audit=RecordingAudit(),
        clock=lambda: NOW,
    )
    app = FastAPI()
    mount_v2(app)
    app.dependency_overrides[get_current_principal] = lambda: _bot(subject_id, channel_id)
    app.dependency_overrides[get_authz_service] = lambda: service
    app.dependency_overrides[get_chat_admission_control] = AllowAllAdmission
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
    discord_owner = memory_subject(_bot(LINKED_DISCORD_ID))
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


def _in_guild(guild_id: str | None, subject_id: str = LINKED_DISCORD_ID) -> PrincipalContext:
    return PrincipalContext(
        subject_id=subject_id,
        tenant_id=guild_id,
        channel_id=CHANNEL_ID,
        source="discord",
        kind="workload",
        scopes=frozenset({"chat:write", "chat:clear"}),
        authentication="workload",
    )


def test_same_discord_user_has_a_separate_memory_per_guild() -> None:
    assert memory_subject(_in_guild("g1")) != memory_subject(_in_guild("g2"))
    assert memory_subject(_in_guild("g1")) == memory_subject(_in_guild("g1"))
    assert memory_subject_uuid(_in_guild("g1")) == uuid.UUID(memory_subject(_in_guild("g1")))


def test_different_users_in_one_guild_do_not_share_memory() -> None:
    assert memory_subject(_in_guild("g1")) != memory_subject(_in_guild("g1", UNLINKED_DISCORD_ID))


def test_a_dm_keeps_the_plain_discord_id_as_its_memory_subject() -> None:
    assert memory_subject(_in_guild(None)) == normalize_user_id_str(LINKED_DISCORD_ID)


def test_web_account_memory_subject_is_unchanged() -> None:
    account = str(ACCOUNT_ID)
    web = PrincipalContext(
        subject_id=account,
        tenant_id=None,
        channel_id=None,
        source="web",
        kind="user",
        scopes=frozenset({"chat:write"}),
        authentication="account",
    )

    assert memory_subject(web) == normalize_user_id_str(account)
    assert memory_subject_uuid(web) == normalize_user_id(account)


def test_elevated_erasure_targets_the_member_in_the_tokens_guild() -> None:
    admin_token = _in_guild("g1", "admin-1")

    assert memory_subject(admin_token, LINKED_DISCORD_ID) == memory_subject(_in_guild("g1"))


def test_v2_turn_owner_is_the_guild_scoped_memory_subject(runtime) -> None:
    _turn_as(LINKED_DISCORD_ID)

    assert runtime.turns.requests[0].owner == memory_subject(_bot(LINKED_DISCORD_ID))
    assert runtime.turns.requests[0].owner != normalize_user_id_str(LINKED_DISCORD_ID)
