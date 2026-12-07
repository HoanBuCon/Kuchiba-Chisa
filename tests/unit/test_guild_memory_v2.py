"""Admin `/clear` over v2: authorization, isolation, idempotency, mode scope (IAM-009)."""

from __future__ import annotations

import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.application.dependencies import (
    get_chat_admission_control,
    get_clear_community_memory_use_case,
    get_clear_guild_memory_use_case,
)
from app.application.security.memory_subject import guild_member_key, memory_subject
from app.application.usecases.clear_guild_memory import ClearGuildMemoryUseCase
from app.domain.value_objects.principal import PrincipalContext
from app.infrastructure.database.engine import get_db_session
from app.infrastructure.database.repositories.guild_member_repository import GuildMemberRepository
from app.interface.api.dependencies.security import get_current_principal
from app.interface.api.routes import guild_memory_v2
from app.shared.utils.user_identity import normalize_user_id_str

GUILD = "guild-1"
OTHER_GUILD = "guild-2"
WEB_ACCOUNT = str(uuid.uuid4())

ADMIN_COMMUNITY = "community:clear:any"
ADMIN_PRIVATE = "chat:clear:any"


def _bot(*scopes: str, tenant_id: str | None = GUILD, channel_id: str | None = "channel-1"):
    return PrincipalContext(
        subject_id="admin-1",
        tenant_id=tenant_id,
        channel_id=channel_id,
        source="discord",
        kind="workload",
        scopes=frozenset(scopes),
        authentication="workload",
    )


class Directory:
    """Mirrors the SQL: only the asked guild's members come back."""

    def __init__(self, members_by_guild: dict[str, list[str]]) -> None:
        self.members_by_guild = members_by_guild

    def factory(self, session):
        return self

    async def member_ids(self, guild_id: str) -> list[str]:
        return list(self.members_by_guild.get(guild_id, []))


class OwnerStore:
    """Memory is filed per owner key, so the erased scope is exactly the keys executed."""

    def __init__(self, owners, fail_on: set[str] | None = None) -> None:
        self.memory = {owner: "kept" for owner in owners}
        self.executed: list[str] = []
        self.fail_on = fail_on or set()

    async def execute(self, session, owner):
        self.executed.append(owner)
        if owner in self.fail_on:
            return {"job_id": "job", "status": "retry_required"}
        self.memory.pop(owner, None)
        return {"job_id": "job", "status": "completed"}


class CommunityStore:
    def __init__(self, status: str = "completed") -> None:
        self.status = status
        self.calls: list[dict] = []

    async def execute(self, session, guild_id, scope="all", channel_id=None, user_id=None):
        self.calls.append(
            {"guild_id": guild_id, "scope": scope, "channel_id": channel_id, "user_id": user_id}
        )
        return {"job_id": "job", "status": self.status}


class Admission:
    def __init__(self, blocked: set[str] | None = None) -> None:
        self.blocked = blocked or set()

    async def ensure_workload_target_allowed(self, session, principal, target):
        from app.application.security.chat_admission import WorkloadTargetDeniedError

        if target in self.blocked:
            raise WorkloadTargetDeniedError


class World:
    """Two guilds, a DM user and a web account, all holding memory."""

    def __init__(self, community_status: str = "completed", fail_on: set[str] | None = None):
        self.members = {GUILD: ["u1", "u2"], OTHER_GUILD: ["u1", "u3"]}
        self.guild_owners = [
            memory_subject(_bot(tenant_id=g), m) for g, ms in self.members.items() for m in ms
        ]
        self.dm_owner = memory_subject(_bot(tenant_id=None), "u1")
        self.web_owner = memory_subject(_bot(tenant_id=None), WEB_ACCOUNT)
        self.users = OwnerStore(
            [*self.guild_owners, self.dm_owner, self.web_owner], fail_on=fail_on
        )
        self.community = CommunityStore(community_status)
        self.use_case = ClearGuildMemoryUseCase(
            self.users, self.community, Directory(self.members).factory
        )

    def owner(self, guild: str, member: str) -> str:
        return memory_subject(_bot(tenant_id=guild), member)


def _client(world: World, principal: PrincipalContext, monkeypatch, admission=None):
    monkeypatch.setattr(guild_memory_v2.settings, "CHAT_V2_ENABLED", True)
    app = FastAPI()
    app.include_router(guild_memory_v2.router, prefix="/api/v2")
    overrides = app.dependency_overrides
    overrides[get_current_principal] = lambda: principal
    overrides[get_db_session] = lambda: None
    overrides[get_clear_guild_memory_use_case] = lambda: world.use_case
    overrides[get_clear_community_memory_use_case] = lambda: world.community
    overrides[get_chat_admission_control] = lambda: admission or Admission()
    return TestClient(app)


def _delete(client, mode: str):
    return client.delete("/api/v2/guilds/me/memory", params={"mode": mode})


# --- authorization -------------------------------------------------------------------------


@pytest.mark.parametrize("mode", ["community", "private", "all"])
def test_a_non_admin_is_refused_and_nothing_is_erased(monkeypatch, mode) -> None:
    world = World()
    client = _client(world, _bot("chat:write", "chat:clear", "community:clear:self"), monkeypatch)

    assert _delete(client, mode).status_code == 403
    assert world.users.executed == []
    assert world.community.calls == []


def test_community_admin_cannot_erase_private_memory(monkeypatch) -> None:
    world = World()
    client = _client(world, _bot(ADMIN_COMMUNITY), monkeypatch)

    assert _delete(client, "private").status_code == 403
    assert _delete(client, "all").status_code == 403
    assert world.users.executed == []
    assert world.community.calls == []


def test_private_admin_cannot_erase_community_memory(monkeypatch) -> None:
    world = World()
    client = _client(world, _bot(ADMIN_PRIVATE), monkeypatch)

    assert _delete(client, "community").status_code == 403
    assert _delete(client, "all").status_code == 403
    assert world.community.calls == []
    assert world.users.executed == []


def test_a_web_principal_is_refused_even_with_admin_scopes(monkeypatch) -> None:
    world = World()
    web = PrincipalContext(
        subject_id=WEB_ACCOUNT,
        tenant_id=GUILD,
        channel_id=None,
        source="web",
        kind="user",
        scopes=frozenset({ADMIN_COMMUNITY, ADMIN_PRIVATE}),
        authentication="account",
    )
    client = _client(world, web, monkeypatch)

    assert _delete(client, "all").status_code == 403
    assert world.users.executed == []


@pytest.mark.parametrize("tenant_id", [None, "DM"])
def test_a_token_without_a_guild_is_refused(monkeypatch, tenant_id) -> None:
    world = World()
    client = _client(
        world, _bot(ADMIN_COMMUNITY, ADMIN_PRIVATE, tenant_id=tenant_id), monkeypatch
    )

    assert _delete(client, "all").status_code == 403
    assert world.users.executed == []


def test_the_guild_comes_from_the_token_not_the_request(monkeypatch) -> None:
    world = World()
    client = _client(world, _bot(ADMIN_COMMUNITY, ADMIN_PRIVATE), monkeypatch)

    response = client.delete(
        "/api/v2/guilds/me/memory",
        params={"mode": "all", "guild_id": OTHER_GUILD, "tenant_id": OTHER_GUILD},
        headers={"x-guild-id": OTHER_GUILD},
    )

    assert response.status_code == 200
    assert world.community.calls[0]["guild_id"] == GUILD
    assert set(world.users.executed) == {world.owner(GUILD, "u1"), world.owner(GUILD, "u2")}


def test_an_unknown_mode_is_rejected(monkeypatch) -> None:
    client = _client(World(), _bot(ADMIN_COMMUNITY, ADMIN_PRIVATE), monkeypatch)

    assert _delete(client, "everything").status_code == 422


def test_the_route_is_hidden_while_chat_v2_is_off(monkeypatch) -> None:
    client = _client(World(), _bot(ADMIN_COMMUNITY, ADMIN_PRIVATE), monkeypatch)
    monkeypatch.setattr(guild_memory_v2.settings, "CHAT_V2_ENABLED", False)

    assert _delete(client, "all").status_code == 404


# --- scope of each mode and isolation ---------------------------------------------------------


def test_private_erases_every_member_of_this_guild_only(monkeypatch) -> None:
    world = World()
    client = _client(world, _bot(ADMIN_PRIVATE), monkeypatch)

    response = _delete(client, "private")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "members": 2,
        "members_pending": 0,
        "members_skipped": 0,
    }
    assert set(world.users.memory) == {
        world.owner(OTHER_GUILD, "u1"),
        world.owner(OTHER_GUILD, "u3"),
        world.dm_owner,
        world.web_owner,
    }
    assert world.community.calls == []


def test_a_member_in_two_guilds_keeps_the_other_guilds_memory(monkeypatch) -> None:
    world = World()
    client = _client(world, _bot(ADMIN_PRIVATE), monkeypatch)

    _delete(client, "private")

    assert world.owner(OTHER_GUILD, "u1") in world.users.memory
    assert world.dm_owner in world.users.memory


def test_community_touches_only_the_guild_state_and_no_personal_memory(monkeypatch) -> None:
    world = World()
    client = _client(world, _bot(ADMIN_COMMUNITY), monkeypatch)

    response = _delete(client, "community")

    assert response.status_code == 200
    assert world.community.calls == [
        {"guild_id": GUILD, "scope": "all", "channel_id": None, "user_id": None}
    ]
    assert world.users.executed == []


def test_all_clears_community_and_every_members_private_memory(monkeypatch) -> None:
    world = World()
    client = _client(world, _bot(ADMIN_COMMUNITY, ADMIN_PRIVATE), monkeypatch)

    assert _delete(client, "all").status_code == 200

    assert [call["guild_id"] for call in world.community.calls] == [GUILD]
    assert set(world.users.memory) == {
        world.owner(OTHER_GUILD, "u1"),
        world.owner(OTHER_GUILD, "u3"),
        world.dm_owner,
        world.web_owner,
    }


def test_a_member_colliding_with_a_web_account_is_skipped(monkeypatch) -> None:
    world = World()
    client = _client(
        world, _bot(ADMIN_PRIVATE), monkeypatch, admission=Admission(blocked={"u2"})
    )

    response = _delete(client, "private")

    assert response.status_code == 200
    assert response.json()["members_skipped"] == 1
    assert world.owner(GUILD, "u2") in world.users.memory
    assert world.owner(GUILD, "u1") not in world.users.memory


def test_a_guild_with_no_known_members_completes(monkeypatch) -> None:
    world = World()
    world.use_case.directory_factory = Directory({}).factory
    client = _client(world, _bot(ADMIN_PRIVATE), monkeypatch)

    response = _delete(client, "private")

    assert response.status_code == 200
    assert response.json()["members"] == 0


# --- idempotency and retry ----------------------------------------------------------------------


def test_clearing_twice_gives_the_same_outcome(monkeypatch) -> None:
    world = World()
    client = _client(world, _bot(ADMIN_COMMUNITY, ADMIN_PRIVATE), monkeypatch)

    first, second = _delete(client, "all"), _delete(client, "all")

    assert (first.status_code, second.status_code) == (200, 200)
    assert first.json() == second.json()
    assert world.owner(OTHER_GUILD, "u3") in world.users.memory


def test_a_failed_member_returns_202_and_the_rerun_finishes_it(monkeypatch) -> None:
    failing = memory_subject(_bot(), "u2")
    world = World(fail_on={failing})
    client = _client(world, _bot(ADMIN_PRIVATE), monkeypatch)

    first = _delete(client, "private")

    assert first.status_code == 202
    assert first.json()["status"] == "pending_retry"
    assert first.json()["members_pending"] == 1
    assert failing in world.users.memory

    world.users.fail_on.clear()
    second = _delete(client, "private")

    assert second.status_code == 200
    assert failing not in world.users.memory


def test_community_failure_is_reported_as_pending_but_members_are_still_erased(monkeypatch) -> None:
    world = World(community_status="retry_required")
    client = _client(world, _bot(ADMIN_COMMUNITY, ADMIN_PRIVATE), monkeypatch)

    response = _delete(client, "all")

    assert response.status_code == 202
    assert world.owner(GUILD, "u1") not in world.users.memory


def test_responses_carry_counts_only_never_identifiers(monkeypatch) -> None:
    world = World()
    client = _client(world, _bot(ADMIN_PRIVATE), monkeypatch)

    body = _delete(client, "private").text

    assert "u1" not in body and GUILD not in body and "job" not in body


# --- caller's own community footprint --------------------------------------------------------


def test_self_community_uses_the_verified_channel_and_owner(monkeypatch) -> None:
    world = World()
    caller = _bot("community:clear:self", tenant_id=GUILD, channel_id="channel-9")
    client = _client(world, caller, monkeypatch)

    response = client.delete(
        "/api/v2/guilds/me/community-memory", params={"channel_id": "other", "user_id": "victim"}
    )

    assert response.status_code == 200
    assert world.community.calls == [
        {
            "guild_id": GUILD,
            "scope": "self",
            "channel_id": "channel-9",
            "user_id": memory_subject(caller),
        }
    ]
    assert world.users.executed == []


def test_self_community_needs_its_scope_and_a_channel(monkeypatch) -> None:
    world = World()
    no_scope = _client(world, _bot("chat:write"), monkeypatch)
    assert no_scope.delete("/api/v2/guilds/me/community-memory").status_code == 403
    no_channel = _client(world, _bot("community:clear:self", channel_id=None), monkeypatch)
    assert no_channel.delete("/api/v2/guilds/me/community-memory").status_code == 403
    assert world.community.calls == []


# --- adapters -------------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_member_directory_queries_exactly_the_given_guild() -> None:
    class Session:
        statement = None

        async def execute(self, statement):
            Session.statement = statement
            return [("u1",), ("u2",)]

    ids = await GuildMemberRepository(Session()).member_ids(GUILD)

    compiled = Session.statement.compile()
    assert ids == ["u1", "u2"]
    assert "discord_guild_id" in str(compiled)
    assert list(compiled.params.values()) == [GUILD]


def test_member_key_matches_the_chat_memory_key() -> None:
    bot = _bot(tenant_id=GUILD)

    assert guild_member_key(GUILD, "u1") == f"discord:{GUILD}:u1"
    assert normalize_user_id_str(guild_member_key(GUILD, "u1")) == memory_subject(bot, "u1")
