"""Accepts a member's request to delete their account and queues the erasure (P-1)."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app.domain.interfaces.account_erasure import AdminAccountErasureError, IAccountErasure
from app.domain.interfaces.accounts import IAccountRepository, IPasswordHasher
from app.domain.interfaces.authz import IAuthzSnapshotCache
from app.domain.interfaces.background_jobs import IDurableBackgroundJobQueue
from app.domain.interfaces.session import IDbSession
from app.domain.models.account import AccountCredentials, OutboundAccountEmail
from app.domain.models.background_job import (
    AccountErasurePayload,
    BackgroundJobSubmission,
    BackgroundJobType,
    account_erasure_job_key,
)
from app.shared.utils.user_identity import normalize_user_id

# A half-finished erasure is worse than a repeated one, so use the queue's maximum.
ERASURE_MAX_ATTEMPTS = 10
# How recent an OAuth sign-in must be to stand in for a password.
RECENT_SIGN_IN = timedelta(minutes=10)
# Owner of the job rows; never a member key, so erasing members cannot cascade onto them.
ERASURE_JOB_PRINCIPAL = normalize_user_id("account-erasure")


class ReauthenticationRequiredError(Exception):
    """Neither a correct password nor a recent OAuth sign-in was presented."""


class DeletionPendingError(Exception):
    """A request already exists; ``erase_after`` is None once erasure has started."""

    def __init__(self, erase_after: datetime | None) -> None:
        super().__init__("account deletion is pending")
        self.erase_after = erase_after


@dataclass(frozen=True)
class ScheduledDeletion:
    erase_after: datetime
    # Send after the transaction commits.
    email: OutboundAccountEmail | None


class RequestAccountDeletionUseCase:
    def __init__(
        self,
        *,
        repo_factory: Callable[[IDbSession], IAccountRepository],
        account_erasure_factory: Callable[[IDbSession], IAccountErasure],
        queue: IDurableBackgroundJobQueue,
        password_hasher: IPasswordHasher,
        authz_cache: IAuthzSnapshotCache,
        grace: timedelta,
        worker_lease: timedelta,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._repo_factory = repo_factory
        self._account_erasure_factory = account_erasure_factory
        self._queue = queue
        self._hasher = password_hasher
        self._authz_cache = authz_cache
        # Jobs already claimed before the request get one lease to finish writing.
        self._delay = max(grace, worker_lease)
        self._clock = clock

    async def execute(
        self,
        session: IDbSession,
        account_id: uuid.UUID,
        session_id: str | None,
        current_password: str | None,
    ) -> ScheduledDeletion:
        """Runs in the caller's transaction; call ``forget_authority`` after the commit."""
        repo = self._repo_factory(session)
        await repo.lock_account(account_id)
        credentials = await repo.get_credentials_by_id(account_id)
        if credentials is None:
            raise ReauthenticationRequiredError
        if credentials.account.deletion_requested_at is not None:
            raise DeletionPendingError(await repo.unstarted_erasure_at(account_id))
        await self._reauthenticate(repo, credentials, session_id, current_password)
        if await self._account_erasure_factory(session).holds_admin_role(account_id):
            raise AdminAccountErasureError("revoke the admin role before deleting the account")
        return await self._schedule(session, repo, credentials)

    async def forget_authority(self, account_id: uuid.UUID) -> None:
        """Drops the cached permissions so a version change applies at once (IAM-003)."""
        await self._authz_cache.invalidate(account_id)

    async def _schedule(
        self, session: IDbSession, repo: IAccountRepository, credentials: AccountCredentials
    ) -> ScheduledDeletion:
        account = credentials.account
        now = self._clock()
        erase_after = now + self._delay
        ticket = uuid.uuid4()
        await repo.schedule_deletion(account.id, ticket, now)
        await repo.revoke_all_sessions(account.id, now)
        await repo.ensure_erasure_job_owner(ERASURE_JOB_PRINCIPAL)
        await self._queue.enqueue(
            session,
            BackgroundJobSubmission(
                job_type=BackgroundJobType.ACCOUNT_ERASURE,
                idempotency_key=account_erasure_job_key(ticket),
                payload=AccountErasurePayload(ticket).as_json(),
                principal_id=ERASURE_JOB_PRINCIPAL,
                max_attempts=ERASURE_MAX_ATTEMPTS,
                available_at=erase_after,
            ),
        )
        email = None
        if account.email and account.email_verified:
            email = OutboundAccountEmail(
                kind="deletion_scheduled", to=account.email, scheduled_for=erase_after
            )
        return ScheduledDeletion(erase_after, email)

    async def _reauthenticate(
        self,
        repo: IAccountRepository,
        credentials: AccountCredentials,
        session_id: str | None,
        current_password: str | None,
    ) -> None:
        # A stolen access token alone must not be able to destroy the account.
        if credentials.password_hash is None:
            await self._require_recent_sign_in(repo, credentials.account.id, session_id)
            return
        if not current_password or not await asyncio.to_thread(
            self._hasher.verify, current_password, credentials.password_hash
        ):
            raise ReauthenticationRequiredError

    async def _require_recent_sign_in(
        self, repo: IAccountRepository, account_id: uuid.UUID, session_id: str | None
    ) -> None:
        record = await repo.get_session(uuid.UUID(session_id)) if session_id else None
        if (
            record is None
            or record.account_id != account_id
            or record.revoked_at is not None
            or record.auth_method == "password"
            or self._clock() - record.created_at > RECENT_SIGN_IN
        ):
            raise ReauthenticationRequiredError
