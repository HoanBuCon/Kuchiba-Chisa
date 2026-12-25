"""Requesting, refusing and cancelling the deletion of a web account (P-1, IAM-003, IAM-010)."""

from __future__ import annotations

import uuid
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from account_fakes import (
    Clock,
    FakeDbSession,
    FakeJobQueue,
    InMemoryAccountRepository,
    make_service,
)

from app.application.security.accounts import (
    AccountPendingDeletionError,
    AccountTokenInvalidError,
    InvalidCredentialsError,
    SessionInvalidError,
)
from app.application.usecases.request_account_deletion import (
    DeletionPendingError,
    ReauthenticationRequiredError,
    RequestAccountDeletionUseCase,
)
from app.domain.interfaces.account_erasure import AdminAccountErasureError
from app.domain.models.account import VerifiedExternalIdentity
from app.domain.models.background_job import BackgroundJobType
from app.infrastructure.security.password_hasher import PasswordHasher

PASSWORD = "correct horse battery"
EMAIL = "senpai@example.test"
LEASE = timedelta(seconds=300)
GOOGLE = VerifiedExternalIdentity(
    provider="google", subject="g-1", email="oauth@example.test", email_verified=True
)


class _World:
    def __init__(self, *, grace: timedelta = timedelta(days=7), admin: bool = False) -> None:
        self.clock = Clock()
        self.repo = InMemoryAccountRepository()
        self.accounts = make_service(self.repo, self.clock)
        self.cache = SimpleNamespace(invalidate=AsyncMock())
        self.deletion = RequestAccountDeletionUseCase(
            repo_factory=lambda _: self.repo,
            account_erasure_factory=lambda _: SimpleNamespace(
                holds_admin_role=AsyncMock(return_value=admin)
            ),
            queue=FakeJobQueue(self.repo),
            password_hasher=PasswordHasher(),
            authz_cache=self.cache,
            grace=grace,
            worker_lease=LEASE,
            clock=self.clock,
        )
        self.db = FakeDbSession()

    async def password_account(self):
        await self.accounts.register(self.db, EMAIL, PASSWORD)
        row = next(iter(self.repo.accounts.values()))
        row.email_verified = True
        return await self.accounts.login(self.db, EMAIL, PASSWORD)

    async def oauth_account(self):
        return await self.accounts.sign_in_with_external_identity(self.db, GOOGLE)

    async def request(self, issued, password: str | None = PASSWORD):
        return await self.deletion.execute(
            self.db, issued.account.id, str(issued.session_id), password
        )

    def row(self, issued):
        return self.repo.accounts[issued.account.id]

    async def pending_login(self) -> AccountPendingDeletionError:
        with pytest.raises(AccountPendingDeletionError) as raised:
            await self.accounts.login(self.db, EMAIL, PASSWORD)
        return raised.value


@pytest.mark.asyncio
async def test_a_request_locks_the_account_and_queues_one_delayed_job() -> None:
    world = _World()
    issued = await world.password_account()

    scheduled = await world.request(issued)

    row = world.row(issued)
    assert scheduled.erase_after == world.clock.now + timedelta(days=7)
    assert row.deletion_requested_at == world.clock.now and row.authz_ver == 2
    assert all(s["revoked_at"] for s in world.repo.sessions.values())
    [(key, job)] = world.repo.jobs.items()
    submission = job["submission"]
    assert key == f"account-erasure:{row.deletion_ticket}"
    assert submission.job_type is BackgroundJobType.ACCOUNT_ERASURE
    assert submission.payload == {"deletion_ticket": str(row.deletion_ticket)}
    assert submission.available_at == scheduled.erase_after
    assert submission.max_attempts == 10
    assert submission.principal_id in world.repo.job_owners
    assert submission.principal_id != issued.account.id
    assert (scheduled.email.kind, scheduled.email.to) == ("deletion_scheduled", EMAIL)
    assert scheduled.email.scheduled_for == scheduled.erase_after


@pytest.mark.asyncio
async def test_the_job_never_runs_before_the_worker_lease_has_passed() -> None:
    world = _World(grace=timedelta(0))
    issued = await world.password_account()

    scheduled = await world.request(issued)

    assert scheduled.erase_after == world.clock.now + LEASE


@pytest.mark.asyncio
async def test_old_sessions_cannot_be_refreshed_or_used_to_change_the_password() -> None:
    world = _World()
    issued = await world.password_account()
    await world.request(issued)

    with pytest.raises(SessionInvalidError):
        await world.accounts.refresh(world.db, issued.refresh_token)
    assert await world.accounts.get_account(world.db, issued.account.id) is None
    with pytest.raises(InvalidCredentialsError):
        await world.accounts.change_password(
            world.db, issued.account.id, PASSWORD, "another long password"
        )
    assert all(s["revoked_at"] for s in world.repo.sessions.values())


@pytest.mark.asyncio
async def test_a_second_request_reports_the_first_one() -> None:
    world = _World()
    issued = await world.password_account()
    first = await world.request(issued)

    world.clock.advance(minutes=1)
    with pytest.raises(DeletionPendingError) as raised:
        await world.request(issued)

    assert raised.value.erase_after == first.erase_after
    assert len(world.repo.jobs) == 1


@pytest.mark.asyncio
async def test_an_admin_is_refused() -> None:
    world = _World(admin=True)
    issued = await world.password_account()

    with pytest.raises(AdminAccountErasureError):
        await world.request(issued)

    assert world.row(issued).deletion_requested_at is None and not world.repo.jobs


@pytest.mark.parametrize("password", [None, "not the password"])
@pytest.mark.asyncio
async def test_a_password_account_must_send_its_password(password) -> None:
    world = _World()
    issued = await world.password_account()

    with pytest.raises(ReauthenticationRequiredError):
        await world.request(issued, password)

    assert world.row(issued).deletion_requested_at is None


@pytest.mark.asyncio
async def test_an_oauth_account_needs_a_sign_in_from_the_last_ten_minutes() -> None:
    world = _World()
    issued = await world.oauth_account()

    world.clock.advance(minutes=11)
    with pytest.raises(ReauthenticationRequiredError):
        await world.request(issued, None)

    fresh = await world.oauth_account()
    assert (await world.request(fresh, None)).erase_after


@pytest.mark.asyncio
async def test_signing_in_during_the_grace_period_yields_a_single_use_cancel_token() -> None:
    world = _World()
    issued = await world.password_account()
    scheduled = await world.request(issued)

    pending = await world.pending_login()
    assert pending.erase_after == scheduled.erase_after and pending.cancel_token

    restored = await world.accounts.cancel_deletion(world.db, pending.cancel_token)

    row = world.row(issued)
    assert (row.deletion_requested_at, row.deletion_ticket, row.authz_ver) == (None, None, 3)
    assert restored.account.id == issued.account.id and restored.refresh_token
    with pytest.raises(AccountTokenInvalidError):
        await world.accounts.cancel_deletion(world.db, pending.cancel_token)


@pytest.mark.asyncio
async def test_a_cancel_token_expires_and_a_newer_one_replaces_it() -> None:
    world = _World()
    await world.request(await world.password_account())
    first = await world.pending_login()
    second = await world.pending_login()

    with pytest.raises(AccountTokenInvalidError):
        await world.accounts.cancel_deletion(world.db, first.cancel_token)
    world.clock.advance(minutes=11)
    with pytest.raises(AccountTokenInvalidError):
        await world.accounts.cancel_deletion(world.db, second.cancel_token)


@pytest.mark.asyncio
async def test_a_deletion_the_worker_has_started_cannot_be_cancelled() -> None:
    world = _World()
    await world.request(await world.password_account())
    pending = await world.pending_login()
    next(iter(world.repo.jobs.values()))["started"] = True

    with pytest.raises(AccountTokenInvalidError):
        await world.accounts.cancel_deletion(world.db, pending.cancel_token)

    later = await world.pending_login()
    assert (later.cancel_token, later.erase_after) == (None, None)


@pytest.mark.asyncio
async def test_oauth_sign_in_and_linking_respect_a_pending_deletion() -> None:
    world = _World()
    issued = await world.oauth_account()
    await world.request(issued, None)

    with pytest.raises(AccountPendingDeletionError) as raised:
        await world.oauth_account()
    with pytest.raises(SessionInvalidError):
        await world.accounts.sign_in_with_external_identity(
            world.db, GOOGLE, link_to_account_id=issued.account.id
        )

    restored = await world.accounts.cancel_deletion(world.db, raised.value.cancel_token)
    assert restored.account.id == issued.account.id


@pytest.mark.asyncio
async def test_authority_is_dropped_from_the_cache() -> None:
    world = _World()
    account_id = uuid.uuid4()

    await world.deletion.forget_authority(account_id)

    world.cache.invalidate.assert_awaited_once_with(account_id)
