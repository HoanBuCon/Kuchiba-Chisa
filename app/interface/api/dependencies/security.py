"""FastAPI adapters for the centralized authentication and authorization policy."""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.dependencies import (
    get_admin_mfa_service,
    get_admin_session_service,
    get_authz_service,
)
from app.application.security.admin_mfa_service import AdminMfaService
from app.application.security.admin_session_service import (
    AdminSessionInvalidError,
    AdminSessionService,
)
from app.application.security.authorization import AuthorizationError, AuthorizationPolicy
from app.application.security.authz_service import (
    AccountNotFoundError,
    AuthzService,
    StaleAuthzVersionError,
)
from app.domain.models.admin_session import SCOPE_ADMIN, SCOPE_ENROLLMENT, AdminSessionRecord
from app.domain.models.rbac import ADMIN_ONLY_PERMISSIONS, Permission, guest_permissions
from app.domain.value_objects.principal import PrincipalContext
from app.infrastructure.database.engine import get_db_session
from app.infrastructure.security.jwt_authenticator import AuthenticationError, jwt_authenticator
from app.interface.api.dependencies.errors import CLIENT_HEADER, coded_error


def _unauthenticated() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required",
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_principal(request: Request) -> PrincipalContext:
    principal = getattr(request.state, "principal", None)
    if isinstance(principal, PrincipalContext):
        return principal
    try:
        principal = jwt_authenticator.authenticate_bearer(request.headers.get("Authorization"))
    except AuthenticationError as error:
        raise _unauthenticated() from error
    request.state.principal = principal
    return principal


CurrentPrincipal = Annotated[PrincipalContext, Depends(get_current_principal)]


AuthzServiceDep = Annotated[AuthzService, Depends(get_authz_service)]
AdminMfaServiceDep = Annotated[AdminMfaService, Depends(get_admin_mfa_service)]
DbSession = Annotated[AsyncSession, Depends(get_db_session)]


async def _permissions_from_database(
    principal: PrincipalContext, service: AuthzService, session: AsyncSession
) -> frozenset[Permission]:
    try:
        return await service.permissions_for_token(
            session, UUID(principal.subject_id), principal.authz_ver
        )
    except (StaleAuthzVersionError, AccountNotFoundError) as error:
        raise _unauthenticated() from error


async def require_current_account(
    principal: PrincipalContext, service: AuthzService, session: AsyncSession
) -> None:
    """For routes that need no permission: revocation must still reach them (IAM-003)."""
    if principal.authentication != "account":
        return
    # Only an account that is deleted or suspended holds no permission at all (IAM-010).
    if not await _permissions_from_database(principal, service, session):
        raise _unauthenticated()


async def get_effective_permissions(
    principal: CurrentPrincipal, service: AuthzServiceDep, session: DbSession
) -> frozenset[Permission]:
    """Authority comes from the database; the token only names the account (IAM-002)."""
    if principal.authentication == "workload":
        # The bot only names a Discord user; authority comes from a linked account (IAM-009).
        return await service.permissions_for_discord_user(session, principal.subject_id)
    if principal.authentication != "account":
        return guest_permissions()
    # A chat session never carries Admin authority, even for an Admin account (SEC-ADM-004).
    return (await _permissions_from_database(principal, service, session)) - ADMIN_ONLY_PERMISSIONS


EffectivePermissions = Annotated[frozenset[Permission], Depends(get_effective_permissions)]


def require_permission(
    permission: Permission,
) -> Callable[[EffectivePermissions], frozenset[Permission]]:
    def dependency(permissions: EffectivePermissions) -> frozenset[Permission]:
        if permission not in permissions:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
        return permissions

    return dependency


ADMIN_COOKIE = "chisa_admin"
ADMIN_COOKIE_PATH = "/api/v2/admin"
CSRF_HEADER = "x-admin-csrf"
_READ_ONLY_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

AdminSessionServiceDep = Annotated[AdminSessionService, Depends(get_admin_session_service)]


async def get_admin_session(
    request: Request, service: AdminSessionServiceDep, session: DbSession
) -> AdminSessionRecord:
    """The live Admin session behind the cookie; a chat bearer token never opens one."""
    try:
        record = await service.authenticate(session, request.cookies.get(ADMIN_COOKIE))
    except AdminSessionInvalidError as error:
        if request.headers.get("Authorization"):
            raise coded_error(status.HTTP_403_FORBIDDEN, "admin_session_required") from error
        raise coded_error(status.HTTP_401_UNAUTHORIZED, "admin_session_required") from error
    if request.method not in _READ_ONLY_METHODS and not (
        request.headers.get(CLIENT_HEADER) == "web"
        and service.csrf_matches(record, request.headers.get(CSRF_HEADER))
    ):
        raise coded_error(status.HTTP_403_FORBIDDEN, "csrf_failed")
    return record


AdminSession = Annotated[AdminSessionRecord, Depends(get_admin_session)]


def get_admin_principal(record: AdminSession) -> PrincipalContext:
    scope = SCOPE_ENROLLMENT if record.enrollment_only else SCOPE_ADMIN
    return PrincipalContext(
        subject_id=str(record.account_id),
        tenant_id=None,
        channel_id=None,
        source="web",
        kind="user",
        scopes=frozenset({scope}),
        authentication="admin",
        session_id=str(record.id),
        authz_ver=record.authz_ver,
    )


AdminPrincipal = Annotated[PrincipalContext, Depends(get_admin_principal)]


async def get_admin_permissions(
    principal: AdminPrincipal, service: AuthzServiceDep, session: DbSession
) -> frozenset[Permission]:
    return await _permissions_from_database(principal, service, session)


AdminPermissions = Annotated[frozenset[Permission], Depends(get_admin_permissions)]


def require_admin_permission(
    permission: Permission,
) -> Callable[[AdminPrincipal, AdminPermissions], frozenset[Permission]]:
    """Admin routes accept only a full Admin session holding ``permission`` (SEC-ADM-004)."""

    def dependency(
        principal: AdminPrincipal, permissions: AdminPermissions
    ) -> frozenset[Permission]:
        if not principal.has_scope(SCOPE_ADMIN):
            raise coded_error(status.HTTP_403_FORBIDDEN, "mfa_enrollment_required")
        if permission not in permissions:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
        return permissions

    return dependency


def require_admin_enrollment(permissions: AdminPermissions) -> frozenset[Permission]:
    """The bootstrap session may reach enrollment routes only; a full session may too."""
    if Permission.ADMIN_CONSOLE not in permissions:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    return permissions


async def require_step_up_mfa(
    principal: AdminPrincipal, service: AdminMfaServiceDep, session: DbSession
) -> None:
    """Reject with 401 `step_up_required` unless this session passed MFA recently (SEC-ADM-006)."""
    if not await service.has_fresh_step_up(
        session, UUID(principal.subject_id), admin_session_id(principal)
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail={"code": "step_up_required"}
        )


def admin_session_id(principal: PrincipalContext) -> UUID:
    """The Admin session an admin principal stands for; step-up freshness is bound to it."""
    return UUID(str(principal.session_id))


def require_scope(scope: str) -> Callable[[PrincipalContext], PrincipalContext]:
    def dependency(principal: CurrentPrincipal) -> PrincipalContext:
        try:
            AuthorizationPolicy.require_scope(principal, scope)
        except AuthorizationError as error:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="Access denied"
            ) from error
        return principal

    return dependency
