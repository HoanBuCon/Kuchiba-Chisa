"""Admin `/clear` over v2: authorization, isolation, idempotency, mode scope (IAM-009, REL-004)."""

from __future__ import annotations

import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql

from app.application.dependencies import (
    get_clear_community_memory_use_case,
    get_request_guild_clear_use_case,
)
from app.application.security.memory_subject import guild_member_key, memory_subject
from app.application.usecases.clear_guild_memory import ClearGuildMemoryUseCase
from app.application.usecases.request_guild_clear import (
    GUILD_CLEAR_MAX_ATTEMPTS,
    GuildClearTicket,
    RequestGuildClearUseCase,
    guild_clear_principal,
)
from app.config.settings import settings
from app.domain.interfaces.guild_clear_jobs import GuildClearJobState, GuildClearJobView
from app.domain.interfaces.guild_members import GuildMember
from app.domain.models.background_job import BackgroundJobType, ClaimedBackgroundJob
from app.domain.value_objects.principal import PrincipalContext
from app.infrastructure.background.guild_clear_handler import (
    GuildClearIncompleteError,
    GuildClearJobHandler,
)
from app.infrastructure.background.job_handlers import DurableJobPayloadError
from app.infrastructure.database.engine import get_db_session
from app.infrastructure.database.repositories.guild_clear_jobs import PostgresGuildClearJobs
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

    def __init__(
        self,
        members_by_guild: dict[str, list[str]],
        channels: dict[tuple[str, str], list[str]] | None = None,
    ) -> None:
        self.members_by_guild = members_by_guild
        self.channels = channels or {}

    def factory(self, session):
        return self

    async def members(self, guild_id: str) -> list[GuildMember]:
        return [
            GuildMember(member, tuple(self.channels.get((guild_id, member), ())))
            for member in self.members_by_guild.get(guild_id, [])
        ]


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
        self.requests = FakeRequests()

    def owner(self, guild: str, member: str) -> str:
        return memory_subject(_bot(tenant_id=guild), member)


class FakeRequests:
    """Stands in for the queueing use case; records what the route asked for."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []
        self.job_id = uuid.uuid4()
        self.already_queued = False
        self.jobs: dict[tuple[str, uuid.UUID], GuildClearJobView] = {}

    async def execute(self, session, guild_id, mode):
        self.calls.append((guild_id, mode))
        job = GuildClearJobView(self.job_id, mode, GuildClearJobState.RUNNING)
        return GuildClearTicket(job, self.already_queued)

    async def status(self, session, guild_id, job_id):
        return self.jobs.get((guild_id, job_id))


def _client(world: World, principal: PrincipalContext, monkeypatch):
    monkeypatch.setattr(settings, "CHAT_V2_ENABLED", True)
    app = FastAPI()
    app.include_router(guild_memory_v2.router, prefix="/api/v2")
    overrides = app.dependency_overrides
    overrides[get_current_principal] = lambda: principal
    overrides[get_db_session] = lambda: None
    overrides[get_clear_community_memory_use_case] = lambda: world.community
    overrides[get_request_guild_clear_use_case] = lambda: world.requests
    return TestClient(app)


def _delete(client, mode: str):
    return client.delete("/api/v2/guilds/me/memory", params={"mode": mode})


# --- authorization -------------------------------------------------------------------------


@pytest.mark.parametrize("mode", ["community", "private", "all"])
def test_a_non_admin_is_refused_and_nothing_is_queued(monkeypatch, mode) -> None:
    world = World()
    client = _client(world, _bot("chat:write", "chat:clear", "community:clear:self"), monkeypatch)

    assert _delete(client, mode).status_code == 403
    assert world.requests.calls == []


def test_community_admin_cannot_queue_private_memory_erasure(monkeypatch) -> None:
    world = World()
    client = _client(world, _bot(ADMIN_COMMUNITY), monkeypatch)

    assert _delete(client, "private").status_code == 403
    assert _delete(client, "all").status_code == 403
    assert world.requests.calls == []


def test_private_admin_cannot_queue_community_memory_erasure(monkeypatch) -> None:
    world = World()
    client = _client(world, _bot(ADMIN_PRIVATE), monkeypatch)

    assert _delete(client, "community").status_code == 403
    assert _delete(client, "all").status_code == 403
    assert world.requests.calls == []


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
    assert world.requests.calls == []


@pytest.mark.parametrize("tenant_id", [None, "DM"])
def test_a_token_without_a_guild_is_refused(monkeypatch, tenant_id) -> None:
    world = World()
    client = _client(
        world, _bot(ADMIN_COMMUNITY, ADMIN_PRIVATE, tenant_id=tenant_id), monkeypatch
    )

    assert _delete(client, "all").status_code == 403
    assert world.requests.calls == []


def test_the_guild_comes_from_the_token_not_the_request(monkeypatch) -> None:
    world = World()
    client = _client(world, _bot(ADMIN_COMMUNITY, ADMIN_PRIVATE), monkeypatch)

    response = client.delete(
        "/api/v2/guilds/me/memory",
        params={"mode": "all", "guild_id": OTHER_GUILD, "tenant_id": OTHER_GUILD},
        headers={"x-guild-id": OTHER_GUILD},
    )

    assert response.status_code == 202
    assert world.requests.calls == [(GUILD, "all")]


def test_an_unknown_mode_is_rejected(monkeypatch) -> None:
    client = _client(World(), _bot(ADMIN_COMMUNITY, ADMIN_PRIVATE), monkeypatch)

    assert _delete(client, "everything").status_code == 422


def test_the_route_is_hidden_while_chat_v2_is_off(monkeypatch) -> None:
    client = _client(World(), _bot(ADMIN_COMMUNITY, ADMIN_PRIVATE), monkeypatch)
    monkeypatch.setattr(settings, "CHAT_V2_ENABLED", False)

    assert _delete(client, "all").status_code == 404


# --- the request returns a job id instead of waiting ------------------------------------------


def test_clear_returns_202_with_the_job_id_and_no_other_identifier(monkeypatch) -> None:
    world = World()
    client = _client(world, _bot(ADMIN_PRIVATE), monkeypatch)

    response = _delete(client, "private")

    assert response.status_code == 202
    assert response.json() == {
        "status": "accepted",
        "job_id": str(world.requests.job_id),
        "mode": "private",
        "already_queued": False,
    }
    assert GUILD not in response.text and "admin-1" not in response.text


def test_a_repeated_clear_reports_the_job_already_queued(monkeypatch) -> None:
    world = World()
    world.requests.already_queued = True
    client = _client(world, _bot(ADMIN_PRIVATE), monkeypatch)

    assert _delete(client, "private").json()["already_queued"] is True


def _job_url(job_id) -> str:
    return f"/api/v2/guilds/me/memory/jobs/{job_id}"


def test_job_status_reports_the_state_for_an_admin_of_that_mode(monkeypatch) -> None:
    world = World()
    job_id = uuid.uuid4()
    world.requests.jobs[(GUILD, job_id)] = GuildClearJobView(
        job_id, "private", GuildClearJobState.COMPLETED
    )
    client = _client(world, _bot(ADMIN_PRIVATE), monkeypatch)

    response = client.get(_job_url(job_id))

    assert response.status_code == 200
    assert response.json() == {"job_id": str(job_id), "mode": "private", "status": "completed"}


def test_job_status_of_another_guild_reads_as_unknown(monkeypatch) -> None:
    world = World()
    job_id = uuid.uuid4()
    world.requests.jobs[(OTHER_GUILD, job_id)] = GuildClearJobView(
        job_id, "private", GuildClearJobState.RUNNING
    )
    client = _client(world, _bot(ADMIN_PRIVATE), monkeypatch)

    assert client.get(_job_url(job_id)).status_code == 404


def test_job_status_needs_the_scopes_of_the_jobs_mode(monkeypatch) -> None:
    world = World()
    job_id = uuid.uuid4()
    world.requests.jobs[(GUILD, job_id)] = GuildClearJobView(
        job_id, "all", GuildClearJobState.RUNNING
    )

    private_only = _client(world, _bot(ADMIN_PRIVATE), monkeypatch)
    assert private_only.get(_job_url(job_id)).status_code == 403
    member = _client(world, _bot("chat:write", "chat:clear"), monkeypatch)
    assert member.get(_job_url(job_id)).status_code == 403


# --- the worker handler erases exactly the guild in the job ------------------------------------


def _claimed(mode: str, guild_id: str | None = GUILD, payload_guild: str | None = GUILD):
    return ClaimedBackgroundJob(
        job_id=uuid.uuid4(),
        job_type=BackgroundJobType.GUILD_CLEAR,
        idempotency_key=f"guild-clear:{uuid.uuid4().hex}",
        payload={"guild_id": payload_guild, "mode": mode},
        payload_version=1,
        principal_id=guild_clear_principal(GUILD),
        tenant_id=guild_id,
        attempt_count=1,
        max_attempts=GUILD_CLEAR_MAX_ATTEMPTS,
        lease_owner="worker-a",
        lease_token=uuid.uuid4(),
        lease_expires_at=datetime.now(UTC) + timedelta(minutes=5),
    )


class FakeSessions:
    def __init__(self) -> None:
        self.session = AsyncMock()

    def __call__(self):
        return self

    async def __aenter__(self):
        return self.session

    async def __aexit__(self, *exc) -> None:
        return None


async def _run(world: World, mode: str, admission=None) -> FakeSessions:
    sessions = FakeSessions()
    handler = GuildClearJobHandler(sessions, world.use_case, admission or Admission())
    await handler.handle(_claimed(mode))
    return sessions


@pytest.mark.asyncio
async def test_private_erases_every_member_of_this_guild_only() -> None:
    world = World()

    sessions = await _run(world, "private")

    assert set(world.users.memory) == {
        world.owner(OTHER_GUILD, "u1"),
        world.owner(OTHER_GUILD, "u3"),
        world.dm_owner,
        world.web_owner,
    }
    assert world.community.calls == []
    sessions.session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_a_member_in_two_guilds_keeps_the_other_guilds_memory() -> None:
    world = World()

    await _run(world, "private")

    assert world.owner(OTHER_GUILD, "u1") in world.users.memory
    assert world.dm_owner in world.users.memory


@pytest.mark.asyncio
async def test_community_touches_only_the_guild_state_and_no_personal_memory() -> None:
    world = World()

    await _run(world, "community")

    assert world.community.calls == [
        {"guild_id": GUILD, "scope": "all", "channel_id": None, "user_id": None}
    ]
    assert world.users.executed == []


@pytest.mark.asyncio
async def test_all_clears_community_and_every_members_private_memory() -> None:
    world = World()

    await _run(world, "all")

    assert [call["guild_id"] for call in world.community.calls] == [GUILD]
    assert set(world.users.memory) == {
        world.owner(OTHER_GUILD, "u1"),
        world.owner(OTHER_GUILD, "u3"),
        world.dm_owner,
        world.web_owner,
    }


@pytest.mark.asyncio
async def test_a_member_colliding_with_a_web_account_is_skipped() -> None:
    world = World()

    await _run(world, "private", admission=Admission(blocked={"u2"}))

    assert world.owner(GUILD, "u2") in world.users.memory
    assert world.owner(GUILD, "u1") not in world.users.memory


@pytest.mark.asyncio
async def test_a_guild_with_no_known_members_completes() -> None:
    world = World()
    world.use_case.directory_factory = Directory({}).factory

    await _run(world, "private")

    assert world.users.executed == []


@pytest.mark.asyncio
async def test_running_the_job_twice_gives_the_same_outcome() -> None:
    world = World()

    await _run(world, "all")
    await _run(world, "all")

    assert world.owner(OTHER_GUILD, "u3") in world.users.memory
    assert world.owner(GUILD, "u1") not in world.users.memory


@pytest.mark.asyncio
async def test_a_failed_member_makes_the_job_retry_and_the_retry_finishes_it() -> None:
    failing = memory_subject(_bot(), "u2")
    world = World(fail_on={failing})

    with pytest.raises(GuildClearIncompleteError):
        await _run(world, "private")
    assert failing in world.users.memory
    assert world.owner(GUILD, "u1") not in world.users.memory

    world.users.fail_on.clear()
    await _run(world, "private")

    assert failing not in world.users.memory


@pytest.mark.asyncio
async def test_community_failure_retries_the_job_but_members_are_still_erased() -> None:
    world = World(community_status="retry_required")

    with pytest.raises(GuildClearIncompleteError):
        await _run(world, "all")

    assert world.owner(GUILD, "u1") not in world.users.memory


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "job",
    [
        _claimed("all", guild_id=None),
        _claimed("all", payload_guild=OTHER_GUILD),
        _claimed("everything"),
    ],
)
async def test_a_job_that_does_not_match_its_envelope_erases_nothing(job) -> None:
    world = World()
    handler = GuildClearJobHandler(FakeSessions(), world.use_case, Admission())

    with pytest.raises(DurableJobPayloadError):
        await handler.handle(job)

    assert world.users.executed == [] and world.community.calls == []


# --- queueing and de-duplication ----------------------------------------------------------------


class FakeJobs:
    def __init__(self, active: GuildClearJobView | None = None) -> None:
        self.active = active
        self.locked: list[tuple[str, str]] = []
        self.owners: list[uuid.UUID] = []

    async def ensure_owner(self, principal_id):
        self.owners.append(principal_id)

    async def lock(self, guild_id, mode):
        self.locked.append((guild_id, mode))

    async def find_active(self, guild_id, mode):
        return self.active

    async def get(self, guild_id, job_id):
        return self.active


def _request_use_case(jobs: FakeJobs, queue):
    return RequestGuildClearUseCase(queue, lambda session: jobs)


@pytest.mark.asyncio
async def test_a_new_request_queues_one_job_owned_by_a_synthetic_principal() -> None:
    queue, jobs = AsyncMock(), FakeJobs()
    queue.enqueue.return_value = uuid.uuid4()

    ticket = await _request_use_case(jobs, queue).execute(None, GUILD, "all")

    submission = queue.enqueue.await_args.args[1]
    assert (ticket.already_queued, ticket.job.job_id) == (False, queue.enqueue.return_value)
    assert jobs.locked == [(GUILD, "all")]
    assert submission.job_type is BackgroundJobType.GUILD_CLEAR
    assert submission.tenant_id == GUILD
    assert submission.payload == {"guild_id": GUILD, "mode": "all"}
    assert submission.principal_id == guild_clear_principal(GUILD)
    assert submission.max_attempts == GUILD_CLEAR_MAX_ATTEMPTS
    assert jobs.owners == [guild_clear_principal(GUILD)]


def test_the_job_owner_is_never_a_member_memory_key() -> None:
    member_owners = {uuid.UUID(memory_subject(_bot(tenant_id=GUILD), m)) for m in ("u1", "u2")}

    assert guild_clear_principal(GUILD) not in member_owners
    assert guild_clear_principal(GUILD) != guild_clear_principal(OTHER_GUILD)


@pytest.mark.asyncio
async def test_a_request_while_one_is_in_flight_returns_that_job() -> None:
    running = GuildClearJobView(uuid.uuid4(), "all", GuildClearJobState.RUNNING)
    queue, jobs = AsyncMock(), FakeJobs(running)

    ticket = await _request_use_case(jobs, queue).execute(None, GUILD, "all")

    assert ticket == GuildClearTicket(running, already_queued=True)
    queue.enqueue.assert_not_awaited()
    assert jobs.owners == []


@pytest.mark.asyncio
async def test_status_is_read_through_the_guild_scoped_lookup() -> None:
    job = GuildClearJobView(uuid.uuid4(), "private", GuildClearJobState.FAILED)

    found = await _request_use_case(FakeJobs(job), AsyncMock()).status(
        None, GUILD, job.job_id
    )

    assert found == job


@pytest.mark.asyncio
async def test_job_queries_are_scoped_to_the_guild_and_type() -> None:
    statements: list = []

    class Session:
        async def scalar(self, statement):
            statements.append(statement)

        async def execute(self, statement, params=None):
            statements.append(statement)

    jobs = PostgresGuildClearJobs(Session())
    await jobs.lock(GUILD, "all")
    assert await jobs.find_active(GUILD, "all") is None
    assert await jobs.get(GUILD, uuid.uuid4()) is None

    assert "pg_advisory_xact_lock" in str(statements[0])
    for statement in statements[1:]:
        compiled = statement.compile()
        assert "tenant_id" in str(compiled) and "job_type" in str(compiled)
        assert GUILD in compiled.params.values()


@pytest.mark.asyncio
async def test_the_job_owner_row_is_inactive_so_member_sweeps_skip_it() -> None:
    statements: list = []

    class Session:
        async def execute(self, statement, params=None):
            statements.append(statement)

    owner = guild_clear_principal(GUILD)
    await PostgresGuildClearJobs(Session()).ensure_owner(owner)

    compiled = statements[0].compile(dialect=postgresql.dialect())
    assert "ON CONFLICT (id) DO NOTHING" in str(compiled)
    assert compiled.params["is_active"] is False
    assert compiled.params["id"] == owner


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
            return [("u1", GUILD), ("u1", f"{GUILD}:ch:2001"), ("u2", f"{GUILD}:ch:2002")]

    members = await GuildMemberRepository(Session()).members(GUILD)

    compiled = Session.statement.compile()
    assert members == [GuildMember("u1", ("2001",)), GuildMember("u2", ("2002",))]
    assert "discord_guild_id" in str(compiled)
    # The exact guild, or its own channel rows: a longer guild id never matches by prefix.
    assert sorted(compiled.params.values()) == [GUILD, f"{GUILD}:ch:"]


@pytest.mark.asyncio
async def test_guild_erasure_also_erases_each_members_private_channel_memory() -> None:
    world = World()
    world.use_case.directory_factory = Directory(
        world.members, {(GUILD, "u1"): ["2001", "2002"], (OTHER_GUILD, "u1"): ["2003"]}
    ).factory
    scoped = [
        memory_subject(replace(_bot(tenant_id=GUILD), memory_scope=channel), "u1")
        for channel in ("2001", "2002")
    ]
    other = memory_subject(replace(_bot(tenant_id=OTHER_GUILD), memory_scope="2003"), "u1")
    world.users.memory.update(dict.fromkeys([*scoped, other], "kept"))

    await _run(world, "private")

    assert not set(scoped) & set(world.users.memory)
    assert world.owner(GUILD, "u1") not in world.users.memory
    assert other in world.users.memory


def test_member_key_matches_the_chat_memory_key() -> None:
    bot = _bot(tenant_id=GUILD)

    assert guild_member_key(GUILD, "u1") == f"discord:{GUILD}:u1"
    assert normalize_user_id_str(guild_member_key(GUILD, "u1")) == memory_subject(bot, "u1")
