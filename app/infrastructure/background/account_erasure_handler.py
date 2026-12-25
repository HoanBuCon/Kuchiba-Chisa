"""Erases an account once its grace period has passed (P-1, SEC-DATA-002, REL-004)."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.application.security.account_email import AccountEmailDispatcher
from app.application.usecases.erase_account import EraseAccountUseCase
from app.domain.interfaces.accounts import IAccountRepository
from app.domain.models.account import Account, OutboundAccountEmail
from app.domain.models.background_job import BackgroundJobType, ClaimedBackgroundJob
from app.infrastructure.background.job_handlers import DurableJobPayloadError
from app.infrastructure.logging.logger import get_logger

log = get_logger(__name__)


class AccountErasureIncompleteError(RuntimeError):
    """Some erasure is still pending, so the durable queue must run the job again."""


class AccountErasureJobHandler:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        repo_factory: Callable[[Any], IAccountRepository],
        erase_account: EraseAccountUseCase,
        dispatcher: AccountEmailDispatcher,
    ) -> None:
        self._sessions = session_factory
        self._repo_factory = repo_factory
        self._erase_account = erase_account
        self._dispatcher = dispatcher

    async def handle(self, job: ClaimedBackgroundJob) -> None:
        ticket = _ticket_of(job)
        async with self._sessions() as session:
            account = await self._repo_factory(session).get_by_deletion_ticket(ticket)
            if account is None:
                log.info("Account erasure has nothing to do", job_id=str(job.job_id))
                return
            outcome = await self._erase_account.execute(session, account.id)
        if outcome["status"] != "completed":
            raise AccountErasureIncompleteError("account erasure has pending steps")
        log.info("Account erasure job finished", job_id=str(job.job_id))
        await self._notify(account)

    async def _notify(self, account: Account) -> None:
        # The address is held only in memory, so a failed send is not retried.
        if account.email and account.email_verified:
            await self._dispatcher.deliver(
                OutboundAccountEmail(kind="deletion_completed", to=account.email)
            )


def _ticket_of(job: ClaimedBackgroundJob) -> uuid.UUID:
    if job.job_type is not BackgroundJobType.ACCOUNT_ERASURE or job.payload_version != 1:
        raise DurableJobPayloadError("job type or payload version mismatch")
    try:
        return uuid.UUID(str(job.payload.get("deletion_ticket")))
    except ValueError as error:
        raise DurableJobPayloadError("invalid deletion ticket") from error
