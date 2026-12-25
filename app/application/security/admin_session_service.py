"""Admin sign-in and the separate Admin session (SEC-ADM-002, SEC-ADM-003, SEC-ADM-004).

An Admin session is opened only with password plus TOTP. The single exception is the
bootstrap window right after the CLI grant: an Admin who has no confirmed factor yet gets a
short session that may enroll one and nothing else.
"""

from __future__ import annotations

import hmac
import secrets
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from app.application.security.accounts import (
    AccountAuthService,
    EmailNotVerifiedError,
    InvalidCredentialsError,
    hash_refresh_token,
)
from app.application.security.admin_mfa_service import AdminMfaService
from app.application.security.authz_service import AuthzService
from app.domain.interfaces.admin_session import IAdminSessionRepository
from app.domain.models.admin_session import (
    ABSOLUTE_TTL,
    ENROLLMENT_TTL,
    AdminSessionRecord,
)
from app.domain.models.rbac import Permission

MAX_SECRET_CHARS = 256
SECRET_BYTES = 32


class AdminLoginRejectedError(Exception):
    """Wrong credentials or not an Admin. Deliberately carries no reason."""


class MfaCodeRequiredError(Exception):
    """The password was right but no TOTP or recovery code came with it."""


class MfaEnrollmentRequiredError(Exception):
    """No confirmed factor and the bootstrap window is closed; the CLI must re-grant."""


class AdminSessionInvalidError(Exception):
    """Cookie missing, unknown, expired, idle or revoked."""


@dataclass(frozen=True, slots=True)
class IssuedAdminSession:
    record: AdminSessionRecord
    token: str
    csrf_token: str


class AdminSessionService:
    def __init__(
        self,
        *,
        repo_factory: Callable[[Any], IAdminSessionRepository],
        accounts: AccountAuthService,
        authz: AuthzService,
        mfa: AdminMfaService,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._repo_factory = repo_factory
        self._accounts = accounts
        self._authz = authz
        self._mfa = mfa
        self._clock = clock

    async def login(
        self,
        session: Any,
        email: str,
        password: str,
        code: str | None,
        *,
        recovery: bool = False,
    ) -> IssuedAdminSession:
        try:
            account = await self._accounts.authenticate_password(session, email, password)
        except (InvalidCredentialsError, EmailNotVerifiedError) as error:
            raise AdminLoginRejectedError from error
        authority = await self._authz.login_authority(session, account.id)
        if Permission.ADMIN_CONSOLE not in authority.permissions:
            raise AdminLoginRejectedError
        session_id = uuid.uuid4()
        if not await self._mfa.has_confirmed_factor(session, account.id):
            if not authority.bootstrap_open:
                raise MfaEnrollmentRequiredError
            return await self._open(
                session, account.id, session_id, authority.authz_ver, enrollment_only=True
            )
        if not code:
            raise MfaCodeRequiredError
        verify = self._mfa.verify_recovery_code if recovery else self._mfa.verify
        await verify(session, account.id, session_id, code)
        return await self._open(
            session, account.id, session_id, authority.authz_ver, enrollment_only=False
        )

    async def authenticate(self, session: Any, token: str | None) -> AdminSessionRecord:
        """Resolve a cookie to a live session and restart its idle timer."""
        if not token or len(token) > MAX_SECRET_CHARS:
            raise AdminSessionInvalidError
        repo = self._repo_factory(session)
        now = self._clock()
        record = await repo.get_by_token_hash(hash_refresh_token(token))
        if record is None or not record.is_active(now):
            raise AdminSessionInvalidError
        await repo.touch(record.id, now)
        return record

    @staticmethod
    def csrf_matches(record: AdminSessionRecord, csrf_token: str | None) -> bool:
        if not csrf_token or len(csrf_token) > MAX_SECRET_CHARS:
            return False
        return hmac.compare_digest(record.csrf_hash, hash_refresh_token(csrf_token))

    async def complete_enrollment(self, session: Any, record: AdminSessionRecord) -> None:
        """A confirmed first factor upgrades the bootstrap session to a full one."""
        if record.enrollment_only:
            await self._repo_factory(session).promote(record.id, record.created_at + ABSOLUTE_TTL)

    async def revoke(self, session: Any, session_id: uuid.UUID) -> None:
        await self._repo_factory(session).revoke(session_id, self._clock())

    async def revoke_all(self, session: Any, account_id: uuid.UUID) -> int:
        return await self._repo_factory(session).revoke_all(account_id, self._clock())

    async def _open(
        self,
        session: Any,
        account_id: uuid.UUID,
        session_id: uuid.UUID,
        authz_ver: int,
        *,
        enrollment_only: bool,
    ) -> IssuedAdminSession:
        now = self._clock()
        token = secrets.token_urlsafe(SECRET_BYTES)
        csrf_token = secrets.token_urlsafe(SECRET_BYTES)
        record = AdminSessionRecord(
            id=session_id,
            account_id=account_id,
            token_hash=hash_refresh_token(token),
            csrf_hash=hash_refresh_token(csrf_token),
            authz_ver=authz_ver,
            enrollment_only=enrollment_only,
            created_at=now,
            last_seen_at=now,
            expires_at=now + (ENROLLMENT_TTL if enrollment_only else ABSOLUTE_TTL),
        )
        await self._repo_factory(session).create(record)
        return IssuedAdminSession(record, token, csrf_token)
