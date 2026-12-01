"""Server-side authority: permissions, stale-token detection, role changes (IAM-002/003)."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from app.domain.interfaces.authz import IAuthzRepository, IAuthzSnapshotCache, IRoleAuditSink
from app.domain.models.admin_session import bootstrap_window_open
from app.domain.models.rbac import (
    EXPIRY_ACTOR,
    AccountAuthzState,
    AccountSummary,
    AuthzSnapshot,
    GrantRejection,
    Permission,
    Role,
    RoleAssignment,
    RoleAuditAction,
    RoleAuditEvent,
    effective_permissions,
    grant_rejection,
    guest_permissions,
)

SUPERSEDED_REASON = "superseded"
EXPIRED_REASON = "expired"


@dataclass(frozen=True)
class DiscordIdentity:
    """Whether a Discord user is linked, and the authority that link resolves to."""

    linked: bool
    permissions: frozenset[Permission]


class StaleAuthzVersionError(Exception):
    """The token was minted before the account's authority last changed."""


class AccountNotFoundError(LookupError):
    """No account has this ID."""


class RoleChangeRejectedError(ValueError):
    """The grant or revoke request is not acceptable (missing reason, bad expiry)."""


class GrantIneligibleError(Exception):
    """The target account does not meet the grant conditions (ROLE-003)."""

    def __init__(self, rejection: GrantRejection) -> None:
        super().__init__(rejection.value)
        self.rejection = rejection


@dataclass(frozen=True, slots=True)
class LoginAuthority:
    """What the database says about an account at the moment it signs in to the Admin console."""

    permissions: frozenset[Permission]
    authz_ver: int
    bootstrap_open: bool


class AuthzService:
    def __init__(
        self,
        *,
        repo_factory: Callable[[Any], IAuthzRepository],
        cache: IAuthzSnapshotCache,
        audit: IRoleAuditSink,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._repo_factory = repo_factory
        self._cache = cache
        self._audit = audit
        self._clock = clock

    async def permissions_for_token(
        self, session: Any, account_id: uuid.UUID, token_authz_ver: int | None
    ) -> frozenset[Permission]:
        """Permissions come from the database; the token only proves it is not out of date."""
        snapshot = await self._snapshot(session, account_id)
        if token_authz_ver != snapshot.authz_ver:
            raise StaleAuthzVersionError
        return snapshot.permissions

    async def login_authority(self, session: Any, account_id: uuid.UUID) -> LoginAuthority:
        """Uncached authority for an Admin sign-in; a stale cache must not open a session."""
        state = await self._require_account(self._repo_factory(session), account_id)
        now = self._clock()
        return LoginAuthority(
            permissions=effective_permissions(state.status, state.assignments, now),
            authz_ver=state.authz_ver,
            bootstrap_open=bootstrap_window_open(state.assignments, now),
        )

    async def permissions_for_discord_user(
        self, session: Any, discord_user_id: str
    ) -> frozenset[Permission]:
        """Resolve a bot-supplied Discord user only through a linked identity (IAM-009).

        An unlinked user is a Discord guest; the bot cannot claim any role.
        """
        return (await self.discord_identity(session, discord_user_id)).permissions

    async def discord_identity(self, session: Any, discord_user_id: str) -> DiscordIdentity:
        """Link state plus permissions; a link to a missing account counts as unlinked."""
        repo = self._repo_factory(session)
        account_id = await repo.get_account_id_by_identity("discord", discord_user_id)
        if account_id is None:
            return DiscordIdentity(linked=False, permissions=guest_permissions())
        try:
            snapshot = await self._snapshot(session, account_id)
        except AccountNotFoundError:
            return DiscordIdentity(linked=False, permissions=guest_permissions())
        return DiscordIdentity(linked=True, permissions=snapshot.permissions)

    async def grant_chia_con(
        self,
        session: Any,
        *,
        account_id: uuid.UUID,
        granted_by: str,
        reason: str,
        expires_at: datetime | None = None,
    ) -> None:
        await self._grant_role(
            session, Role.CHIA_CON, account_id, granted_by, reason, expires_at
        )

    async def grant_admin(
        self, session: Any, *, account_id: uuid.UUID, granted_by: str, reason: str
    ) -> None:
        """Server CLI only: no API route may call this (SEC-ADM-001, SEC-ADM-012)."""
        await self._grant_role(session, Role.ADMIN, account_id, granted_by, reason, None)

    async def revoke_admin(
        self, session: Any, *, account_id: uuid.UUID, revoked_by: str, reason: str
    ) -> bool:
        """Server CLI only: no API route may call this (SEC-ADM-001, SEC-ADM-012)."""
        return await self._revoke_role(session, Role.ADMIN, account_id, revoked_by, reason)

    async def _grant_role(
        self,
        session: Any,
        role: Role,
        account_id: uuid.UUID,
        granted_by: str,
        reason: str,
        expires_at: datetime | None,
    ) -> None:
        reason = self._required_reason(reason)
        now = self._clock()
        if expires_at is not None and expires_at <= now:
            raise RoleChangeRejectedError("expiry is in the past")
        repo = self._repo_factory(session)
        summary = await self._require_summary(repo, account_id)
        rejection = grant_rejection(summary)
        if rejection is not None:
            raise GrantIneligibleError(rejection)
        # A re-grant replaces the live assignment, so there is one per account and role.
        await repo.revoke_active(account_id, role, granted_by, SUPERSEDED_REASON, now)
        await repo.add_assignment(
            RoleAssignment(
                account_id=account_id,
                role=role,
                granted_by=granted_by,
                granted_at=now,
                reason=reason,
                expires_at=expires_at,
            )
        )
        authz_ver = await self._publish_change(repo, account_id)
        await self._audit.record(
            session,
            RoleAuditEvent(
                RoleAuditAction.GRANT,
                granted_by,
                account_id,
                role,
                reason,
                now,
                expires_at,
                authz_ver,
            )
        )

    async def account_summary(self, session: Any, account_id: uuid.UUID) -> AccountSummary:
        return await self._require_summary(self._repo_factory(session), account_id)

    async def expire_assignments(self, session: Any) -> int:
        """Revoke assignments past their expiry as `system:expiry` (ROLE-006)."""
        repo = self._repo_factory(session)
        now = self._clock()
        expired = await repo.revoke_expired(EXPIRY_ACTOR, EXPIRED_REASON, now)
        for account_id, role in expired:
            authz_ver = await self._publish_change(repo, account_id)
            await self._audit.record(
                session,
                RoleAuditEvent(
                    RoleAuditAction.EXPIRE,
                    EXPIRY_ACTOR,
                    account_id,
                    role,
                    EXPIRED_REASON,
                    now,
                    authz_ver_after=authz_ver,
                )
            )
        return len(expired)

    async def revoke_chia_con(
        self, session: Any, *, account_id: uuid.UUID, revoked_by: str, reason: str
    ) -> bool:
        return await self._revoke_role(session, Role.CHIA_CON, account_id, revoked_by, reason)

    async def _revoke_role(
        self, session: Any, role: Role, account_id: uuid.UUID, revoked_by: str, reason: str
    ) -> bool:
        reason = self._required_reason(reason)
        repo = self._repo_factory(session)
        await self._require_account(repo, account_id)
        now = self._clock()
        revoked = await repo.revoke_active(account_id, role, revoked_by, reason, now)
        if not revoked:
            return False
        authz_ver = await self._publish_change(repo, account_id)
        await self._audit.record(
            session,
            RoleAuditEvent(
                RoleAuditAction.REVOKE,
                revoked_by,
                account_id,
                role,
                reason,
                now,
                authz_ver_after=authz_ver,
            )
        )
        return True

    async def _snapshot(self, session: Any, account_id: uuid.UUID) -> AuthzSnapshot:
        cached = await self._cache.get(account_id)
        if cached is not None:
            return cached
        state = await self._require_account(self._repo_factory(session), account_id)
        snapshot = AuthzSnapshot(
            state.authz_ver, effective_permissions(state.status, state.assignments, self._clock())
        )
        await self._cache.set(account_id, snapshot)
        return snapshot

    async def _publish_change(self, repo: IAuthzRepository, account_id: uuid.UUID) -> int:
        authz_ver = await repo.bump_authz_ver(account_id)
        await self._cache.invalidate(account_id)
        return authz_ver

    @staticmethod
    async def _require_summary(repo: IAuthzRepository, account_id: uuid.UUID) -> AccountSummary:
        summary = await repo.get_summary(account_id)
        if summary is None:
            raise AccountNotFoundError
        return summary

    @staticmethod
    async def _require_account(repo: IAuthzRepository, account_id: uuid.UUID) -> AccountAuthzState:
        state = await repo.get_state(account_id)
        if state is None:
            raise AccountNotFoundError
        return state

    @staticmethod
    def _required_reason(reason: str) -> str:
        cleaned = reason.strip()
        if not cleaned:
            raise RoleChangeRejectedError("a reason is required")
        return cleaned
