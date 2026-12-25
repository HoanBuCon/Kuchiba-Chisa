"""Pins the status, body and headers of every shared route error (R-017, STD-API-003)."""

from __future__ import annotations

import uuid

import httpx
import pytest
from fastapi import FastAPI

from app.application.dependencies import (
    get_account_auth_service,
    get_admin_mfa_service,
    get_admin_session_service,
    get_authz_service,
)
from app.application.security.admin_mfa_service import MfaAlreadyEnrolledError
from app.application.security.admin_session_service import (
    AdminLoginRejectedError,
    AdminSessionInvalidError,
)
from app.application.security.authz_service import AccountNotFoundError
from app.config.settings import settings
from app.domain.models.admin_session import SCOPE_ADMIN, SCOPE_ENROLLMENT
from app.domain.models.rbac import Permission
from app.domain.value_objects.principal import PrincipalContext
from app.infrastructure.database.engine import get_db_session
from app.interface.api.dependencies.security import (
    get_admin_permissions,
    get_admin_principal,
    get_admin_session,
    get_current_principal,
)
from app.interface.api.routes import admin_mfa, admin_roles, admin_session, auth, guild_memory_v2

CLIENT = {"x-chisa-client": "web"}
LOGIN = {"email": "senpai@example.com", "password": "correct horse battery"}
ACCOUNT = uuid.uuid4()
SUMMARY_URL = f"/admin/accounts/{ACCOUNT}/summary"
ERROR_HEADERS = {"content-length", "content-type"}


class _Rejecting:
    """A service whose every call fails the way the test needs."""

    def __init__(self, error: Exception) -> None:
        self._error = error

    def __getattr__(self, name: str):
        async def call(*args, **kwargs):
            raise self._error

        return call


class _SessionWithBadCsrf:
    async def authenticate(self, session, token):
        return object()

    def csrf_matches(self, record, token) -> bool:
        return False


def _principal(scope: str = SCOPE_ADMIN) -> PrincipalContext:
    return PrincipalContext(
        subject_id=str(ACCOUNT),
        tenant_id=None,
        channel_id=None,
        source="web",
        kind="user",
        scopes=frozenset({scope}),
        authentication="admin",
        session_id=str(uuid.uuid4()),
        authz_ver=1,
    )


def _returning(value):
    # A parameter would be read by FastAPI as a query field, so the value is closed over.
    return lambda: value


def _app(overrides: dict) -> FastAPI:
    app = FastAPI()
    for module in (auth, admin_session, admin_mfa, admin_roles, guild_memory_v2):
        app.include_router(module.router)
    stubs = {get_db_session: None, get_account_auth_service: None, **overrides}
    for dependency, value in stubs.items():
        app.dependency_overrides[dependency] = _returning(value)
    return app


async def _assert_error(
    app: FastAPI, method: str, url: str, status_code: int, detail, **request
) -> None:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.request(method, url, **request)
    assert response.status_code == status_code
    assert response.json() == {"detail": detail}
    assert set(response.headers) == ERROR_HEADERS


@pytest.mark.parametrize(
    ("url", "body"),
    [("/auth/verify-email", {"token": "t" * 43}), ("/admin/session/login", LOGIN)],
)
async def test_missing_client_header_is_a_plain_403(url, body) -> None:
    app = _app({get_admin_session_service: None})
    await _assert_error(app, "POST", url, 403, "Access denied", json=body)


async def test_admin_login_rejection_is_coded(monkeypatch) -> None:
    async def unthrottled(*args) -> None:
        return None

    monkeypatch.setattr(admin_session, "throttle_identity", unthrottled)
    app = _app({get_admin_session_service: _Rejecting(AdminLoginRejectedError())})
    await _assert_error(
        app,
        "POST",
        "/admin/session/login",
        401,
        {"code": "invalid_credentials"},
        json=LOGIN,
        headers=CLIENT,
    )


async def test_admin_mfa_rejection_is_coded() -> None:
    app = _app(
        {
            get_admin_principal: _principal(),
            get_admin_permissions: frozenset({Permission.ADMIN_CONSOLE}),
            get_admin_mfa_service: _Rejecting(MfaAlreadyEnrolledError()),
        }
    )
    await _assert_error(app, "POST", "/admin/mfa/enroll", 409, {"code": "mfa_already_enrolled"})


async def test_admin_role_rejection_is_coded() -> None:
    app = _app(
        {
            get_admin_principal: _principal(),
            get_admin_permissions: frozenset({Permission.ACCOUNT_READ_METADATA}),
            get_authz_service: _Rejecting(AccountNotFoundError()),
        }
    )
    await _assert_error(app, "GET", SUMMARY_URL, 404, {"code": "account_not_found"})


@pytest.mark.parametrize(("headers", "status_code"), [({}, 401), ({"Authorization": "x"}, 403)])
async def test_missing_admin_session_is_coded_without_a_challenge(headers, status_code) -> None:
    app = _app({get_admin_session_service: _Rejecting(AdminSessionInvalidError())})
    await _assert_error(
        app, "GET", SUMMARY_URL, status_code, {"code": "admin_session_required"}, headers=headers
    )


async def test_failed_csrf_is_coded() -> None:
    app = _app({get_admin_session_service: _SessionWithBadCsrf()})
    await _assert_error(app, "POST", "/admin/mfa/enroll", 403, {"code": "csrf_failed"})


async def test_enrollment_session_on_an_admin_route_is_coded() -> None:
    app = _app(
        {
            get_admin_session: None,
            get_admin_principal: _principal(SCOPE_ENROLLMENT),
            get_admin_permissions: frozenset(),
        }
    )
    await _assert_error(app, "GET", SUMMARY_URL, 403, {"code": "mfa_enrollment_required"})


async def test_disabled_guild_memory_is_a_plain_404(monkeypatch) -> None:
    monkeypatch.setattr(settings, "CHAT_V2_ENABLED", False)
    app = _app({get_current_principal: _principal()})
    await _assert_error(app, "DELETE", "/guilds/me/community-memory", 404, "Not found")


async def test_guild_memory_denial_is_a_plain_403(monkeypatch) -> None:
    monkeypatch.setattr(settings, "CHAT_V2_ENABLED", True)
    app = _app({get_current_principal: _principal()})
    await _assert_error(app, "DELETE", "/guilds/me/community-memory", 403, "Access denied")
