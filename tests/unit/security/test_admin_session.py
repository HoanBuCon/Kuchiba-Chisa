"""Separate Admin session: password + TOTP, TTLs, CSRF, revocation (SEC-ADM-002/003/004)."""

from __future__ import annotations

import uuid
from datetime import timedelta

import pyotp
import pytest
from authz_fakes import NOW, FakeRepo, MemoryCache, RecordingAudit
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from mfa_fakes import FakeMfaRepo

from app.application.dependencies import (
    get_admin_audit_log,
    get_admin_mfa_service,
    get_admin_session_service,
    get_authz_service,
)
from app.application.security.accounts import InvalidCredentialsError
from app.application.security.admin_mfa_service import AdminMfaService
from app.application.security.admin_session_service import AdminSessionService
from app.application.security.authz_service import AuthzService
from app.config.settings import settings
from app.domain.interfaces.admin_session import IAdminSessionRepository
from app.domain.models.account import Account
from app.domain.models.admin_session import (
    ABSOLUTE_TTL,
    BOOTSTRAP_WINDOW,
    ENROLLMENT_TTL,
    IDLE_TTL,
)
from app.domain.models.rbac import (
    ADMIN_ONLY_PERMISSIONS,
    Permission,
    Role,
    RoleAssignment,
)
from app.domain.services.audit_chain import ChainVerification
from app.domain.value_objects.principal import PrincipalContext
from app.infrastructure.database.engine import get_db_session
from app.infrastructure.security.totp_engine import DerivedKeyMfaSecretVault, PyOtpTotpEngine
from app.interface.api.dependencies.security import (
    get_current_principal,
    get_effective_permissions,
    require_permission,
)
from app.interface.api.routes import admin_audit, admin_mfa, admin_roles, admin_session
from tests.support.fakes import CountingSession

ACCOUNT = uuid.uuid4()
TARGET = uuid.uuid4()
PASSWORD = "correct horse battery"
EMAIL = "senpai@example.com"
CLIENT = {"x-chisa-client": "web"}
LOGIN_URL = "/api/v2/admin/session/login"
LOGOUT_URL = "/api/v2/admin/session/logout"
MFA_URL = "/api/v2/admin/mfa"
SUMMARY_URL = f"/api/v2/admin/accounts/{ACCOUNT}/summary"
GRANT_URL = f"/api/v2/admin/accounts/{TARGET}/roles/chia-con/grant"
GRANT_BODY = {"reason": "trusted tester"}
CLI_ACTOR = "cli:ops@host"


class Clock:
    def __init__(self) -> None:
        self.now = NOW

    def __call__(self):
        return self.now

    def advance(self, delta: timedelta) -> None:
        self.now += delta


class FakeAdminSessionRepo(IAdminSessionRepository):
    def __init__(self) -> None:
        self.rows: dict[uuid.UUID, object] = {}

    async def create(self, record):
        self.rows[record.id] = record

    async def get_by_token_hash(self, token_hash):
        return next((r for r in self.rows.values() if r.token_hash == token_hash), None)

    async def touch(self, session_id, now):
        self._replace(session_id, last_seen_at=now)

    async def promote(self, session_id, expires_at):
        self._replace(session_id, enrollment_only=False, expires_at=expires_at)

    async def revoke(self, session_id, now):
        self._replace(session_id, revoked_at=now)

    async def revoke_all(self, account_id, now):
        ids = [r.id for r in self.rows.values() if r.account_id == account_id]
        for session_id in ids:
            self._replace(session_id, revoked_at=now)
        return len(ids)

    def _replace(self, session_id, **changes) -> None:
        from dataclasses import replace

        self.rows[session_id] = replace(self.rows[session_id], **changes)


class _EmptyAuditLog:
    async def list_page(self, session, query, after_seq, limit):
        return []

    async def record_export(self, session, **kwargs):
        return None

    async def verify(self, session):
        return ChainVerification(checked=0, first_broken_seq=None)


class FakeAccounts:
    async def authenticate_password(self, session, email, password):
        if email != EMAIL or password != PASSWORD:
            raise InvalidCredentialsError
        return Account(ACCOUNT, EMAIL, True, True)


class Stack:
    """The real services over in-memory ports, mounted on the real routers."""

    def __init__(self, monkeypatch, *, granted_by: str = CLI_ACTOR, granted_ago=timedelta(0)):
        monkeypatch.setattr(settings, "AUTH_COOKIE_SECURE", False)

        async def no_throttle(bucket, identity):
            return None

        monkeypatch.setattr(admin_session, "throttle_identity", no_throttle)
        self.clock = Clock()
        self.authz_repo = FakeRepo()
        self.authz_repo.assignments.append(
            RoleAssignment(ACCOUNT, Role.ADMIN, granted_by, NOW - granted_ago, "bootstrap")
        )
        self.mfa_repo = FakeMfaRepo()
        self.sessions = FakeAdminSessionRepo()
        self.authz = AuthzService(
            repo_factory=lambda session: self.authz_repo,
            cache=MemoryCache(),
            audit=RecordingAudit(),
            clock=self.clock,
        )
        self.mfa = AdminMfaService(
            repo_factory=lambda session: self.mfa_repo,
            totp=PyOtpTotpEngine(),
            vault=DerivedKeyMfaSecretVault("x" * 40),
            clock=self.clock,
        )
        self.service = AdminSessionService(
            repo_factory=lambda session: self.sessions,
            accounts=FakeAccounts(),  # type: ignore[arg-type]
            authz=self.authz,
            mfa=self.mfa,
            clock=self.clock,
        )

    def client(self) -> TestClient:
        app = FastAPI()
        for router in (
            admin_session.router,
            admin_mfa.router,
            admin_roles.router,
            admin_audit.router,
        ):
            app.include_router(router, prefix="/api/v2")

        async def fake_session():
            yield CountingSession()

        app.dependency_overrides[get_admin_session_service] = lambda: self.service
        app.dependency_overrides[get_authz_service] = lambda: self.authz
        app.dependency_overrides[get_admin_mfa_service] = lambda: self.mfa
        app.dependency_overrides[get_db_session] = fake_session
        app.dependency_overrides[get_admin_audit_log] = lambda: _EmptyAuditLog()
        return TestClient(app)

    async def enroll_factor(self) -> tuple[str, list[str]]:
        enrollment = await self.mfa.begin_enrollment(CountingSession(), ACCOUNT)
        codes = await self.mfa.confirm_enrollment(
            CountingSession(), ACCOUNT, uuid.uuid4(), self.code(enrollment.secret)
        )
        self.clock.advance(timedelta(seconds=30))
        return enrollment.secret, codes

    def code(self, secret: str) -> str:
        return pyotp.TOTP(secret).at(self.clock.now)


def _login(client: TestClient, **body):
    return client.post(
        LOGIN_URL, json={"email": EMAIL, "password": PASSWORD, **body}, headers=CLIENT
    )


def _write_headers(response) -> dict[str, str]:
    return {**CLIENT, "x-admin-csrf": response.json()["csrf_token"]}


async def _signed_in(monkeypatch, **options):
    stack = Stack(monkeypatch, **options)
    secret, codes = await stack.enroll_factor()
    client = stack.client()
    login = _login(client, code=stack.code(secret))
    assert login.status_code == 200
    return stack, client, secret, codes, login


@pytest.mark.asyncio
async def test_login_with_password_and_totp_opens_a_strict_httponly_admin_session(
    monkeypatch,
) -> None:
    _, client, _, _, login = await _signed_in(monkeypatch)

    cookie = login.headers["set-cookie"].lower()
    assert "chisa_admin=" in cookie and "httponly" in cookie and "samesite=strict" in cookie
    assert "path=/api/v2/admin" in cookie
    assert login.json()["enrollment_only"] is False
    assert login.json()["expires_in"] == int(ABSOLUTE_TTL.total_seconds())
    assert login.json()["idle_timeout_seconds"] == int(IDLE_TTL.total_seconds())
    assert client.get(SUMMARY_URL).status_code == 200


@pytest.mark.asyncio
async def test_login_needs_the_totp_code_once_a_factor_is_confirmed(monkeypatch) -> None:
    stack = Stack(monkeypatch)
    secret, _ = await stack.enroll_factor()
    client = stack.client()

    missing = _login(client)
    wrong = _login(client, code="000000")

    assert missing.status_code == 401 and missing.json()["detail"] == {"code": "mfa_code_required"}
    assert wrong.status_code == 401 and wrong.json()["detail"] == {"code": "invalid_mfa_code"}
    assert "set-cookie" not in missing.headers and "set-cookie" not in wrong.headers
    assert stack.sessions.rows == {}
    assert _login(client, code=stack.code(secret)).status_code == 200


@pytest.mark.asyncio
async def test_login_accepts_a_recovery_code_once(monkeypatch) -> None:
    stack = Stack(monkeypatch)
    _, codes = await stack.enroll_factor()
    client = stack.client()

    first = _login(client, code=codes[0], recovery=True)
    second = _login(client, code=codes[0], recovery=True)

    assert first.status_code == 200
    assert second.status_code == 401


@pytest.mark.parametrize(
    "credentials",
    [{"password": "wrong password"}, {"email": "someone.else@example.com"}],
)
@pytest.mark.asyncio
async def test_bad_credentials_get_one_generic_answer(monkeypatch, credentials) -> None:
    stack = Stack(monkeypatch)
    await stack.enroll_factor()

    response = stack.client().post(
        LOGIN_URL, json={"email": EMAIL, "password": PASSWORD, **credentials}, headers=CLIENT
    )

    assert response.status_code == 401
    assert response.json()["detail"] == {"code": "invalid_credentials"}


@pytest.mark.asyncio
async def test_a_member_with_the_right_password_cannot_open_an_admin_session(monkeypatch) -> None:
    stack = Stack(monkeypatch)
    stack.authz_repo.assignments.clear()

    response = _login(stack.client())

    assert response.status_code == 401
    assert response.json()["detail"] == {"code": "invalid_credentials"}
    assert stack.sessions.rows == {}


def test_login_requires_the_client_header(monkeypatch) -> None:
    client = Stack(monkeypatch).client()

    response = client.post(LOGIN_URL, json={"email": EMAIL, "password": PASSWORD})

    assert response.status_code == 403


@pytest.mark.parametrize(
    ("granted_by", "granted_ago"),
    [
        (CLI_ACTOR, BOOTSTRAP_WINDOW + timedelta(minutes=1)),
        (str(uuid.uuid4()), timedelta(0)),
    ],
)
def test_admin_without_a_factor_is_refused_outside_the_bootstrap_window(
    monkeypatch, granted_by, granted_ago
) -> None:
    stack = Stack(monkeypatch, granted_by=granted_by, granted_ago=granted_ago)

    response = _login(stack.client())

    assert response.status_code == 403
    assert response.json()["detail"] == {"code": "mfa_enrollment_required"}
    assert stack.sessions.rows == {}


def test_bootstrap_session_can_enroll_but_reach_nothing_else(monkeypatch) -> None:
    stack = Stack(monkeypatch)
    client = stack.client()

    login = _login(client)
    headers = _write_headers(login)

    assert login.status_code == 200 and login.json()["enrollment_only"] is True
    assert login.json()["expires_in"] == int(ENROLLMENT_TTL.total_seconds())
    assert client.get(SUMMARY_URL).status_code == 403
    assert client.post(GRANT_URL, json=GRANT_BODY, headers=headers).status_code == 403
    verify = client.post(f"{MFA_URL}/verify", json={"code": "123456"}, headers=headers)
    assert verify.status_code == 403
    enroll = client.post(f"{MFA_URL}/enroll", headers=headers)
    assert enroll.status_code == 200


def test_confirming_the_first_factor_upgrades_the_bootstrap_session(monkeypatch) -> None:
    stack = Stack(monkeypatch)
    client = stack.client()
    headers = _write_headers(_login(client))
    secret = client.post(f"{MFA_URL}/enroll", headers=headers).json()["secret"]

    confirm = client.post(
        f"{MFA_URL}/enroll/confirm", json={"code": stack.code(secret)}, headers=headers
    )

    assert confirm.status_code == 200 and len(confirm.json()["recovery_codes"]) == 10
    assert client.get(SUMMARY_URL).status_code == 200
    assert client.post(GRANT_URL, json=GRANT_BODY, headers=headers).status_code == 200
    # The upgraded session now lives for the full 8 hours, not the bootstrap 30 minutes.
    stack.clock.advance(timedelta(minutes=29))
    assert client.get(SUMMARY_URL).status_code == 200
    stack.clock.advance(timedelta(minutes=29))
    assert client.get(SUMMARY_URL).status_code == 200


def test_bootstrap_session_expires_after_its_short_ttl(monkeypatch) -> None:
    stack = Stack(monkeypatch)
    client = stack.client()
    headers = _write_headers(_login(client))
    stack.clock.advance(ENROLLMENT_TTL + timedelta(seconds=1))

    assert client.post(f"{MFA_URL}/enroll", headers=headers).status_code == 401


@pytest.mark.asyncio
async def test_a_chat_token_of_an_admin_is_rejected_on_admin_routes(monkeypatch) -> None:
    stack = Stack(monkeypatch)
    await stack.enroll_factor()
    client = stack.client()
    bearer = {"Authorization": "Bearer chat-access-token", **CLIENT}

    assert client.get(SUMMARY_URL, headers=bearer).status_code == 403
    assert client.post(GRANT_URL, json=GRANT_BODY, headers=bearer).status_code == 403
    assert client.post(f"{MFA_URL}/enroll", headers=bearer).status_code == 403
    assert client.get(SUMMARY_URL).status_code == 401
    assert stack.authz_repo.assignments[-1].role is Role.ADMIN


@pytest.mark.asyncio
async def test_a_chat_session_of_an_admin_account_carries_no_admin_permissions(
    monkeypatch,
) -> None:
    stack = Stack(monkeypatch)
    chat_principal = PrincipalContext(
        subject_id=str(ACCOUNT),
        tenant_id=None,
        channel_id=None,
        source="web",
        kind="user",
        scopes=frozenset({"chat:write"}),
        authentication="account",
        session_id=str(uuid.uuid4()),
        authz_ver=1,
    )

    permissions = await get_effective_permissions(chat_principal, stack.authz, CountingSession())

    assert not permissions & ADMIN_ONLY_PERMISSIONS
    assert Permission.CHAT_AGENTIC in permissions

    app = FastAPI()

    @app.get("/chat-ping", dependencies=[Depends(require_permission(Permission.ADMIN_CONSOLE))])
    def chat_ping() -> dict[str, str]:
        return {}

    async def fake_session():
        yield CountingSession()

    app.dependency_overrides[get_current_principal] = lambda: chat_principal
    app.dependency_overrides[get_authz_service] = lambda: stack.authz
    app.dependency_overrides[get_db_session] = fake_session
    assert TestClient(app).get("/chat-ping").status_code == 403


@pytest.mark.asyncio
async def test_admin_session_expires_after_30_idle_minutes(monkeypatch) -> None:
    stack, client, _, _, _ = await _signed_in(monkeypatch)

    stack.clock.advance(IDLE_TTL + timedelta(seconds=1))

    assert client.get(SUMMARY_URL).status_code == 401


@pytest.mark.asyncio
async def test_activity_restarts_the_idle_timer_but_not_the_absolute_limit(monkeypatch) -> None:
    stack, client, _, _, _ = await _signed_in(monkeypatch)

    for _ in range(int(ABSOLUTE_TTL / timedelta(minutes=20)) - 1):
        stack.clock.advance(timedelta(minutes=20))
        assert client.get(SUMMARY_URL).status_code == 200
    stack.clock.advance(timedelta(minutes=25))

    assert client.get(SUMMARY_URL).status_code == 401


@pytest.mark.asyncio
async def test_writes_need_the_client_header_and_the_csrf_token(monkeypatch) -> None:
    _, client, _, _, login = await _signed_in(monkeypatch)
    csrf = login.json()["csrf_token"]

    no_csrf = client.post(GRANT_URL, json=GRANT_BODY, headers=CLIENT)
    wrong_csrf = client.post(GRANT_URL, json=GRANT_BODY, headers={**CLIENT, "x-admin-csrf": "nope"})
    no_client = client.post(GRANT_URL, json=GRANT_BODY, headers={"x-admin-csrf": csrf})
    ok = client.post(GRANT_URL, json=GRANT_BODY, headers={**CLIENT, "x-admin-csrf": csrf})

    for rejected in (no_csrf, wrong_csrf, no_client):
        assert rejected.status_code == 403
        assert rejected.json()["detail"] == {"code": "csrf_failed"}
    assert ok.status_code == 200


@pytest.mark.asyncio
async def test_logout_revokes_the_session_and_needs_csrf(monkeypatch) -> None:
    _, client, _, _, login = await _signed_in(monkeypatch)

    assert client.post(LOGOUT_URL, headers=CLIENT).status_code == 403
    assert client.get(SUMMARY_URL).status_code == 200
    assert client.post(LOGOUT_URL, headers=_write_headers(login)).status_code == 204

    assert client.get(SUMMARY_URL).status_code == 401


@pytest.mark.asyncio
async def test_revoking_all_sessions_kills_the_session(monkeypatch) -> None:
    stack, client, _, _, _ = await _signed_in(monkeypatch)

    assert await stack.service.revoke_all(CountingSession(), ACCOUNT) == 1

    assert client.get(SUMMARY_URL).status_code == 401


@pytest.mark.asyncio
async def test_revoking_the_admin_role_kills_the_session(monkeypatch) -> None:
    stack, client, _, _, _ = await _signed_in(monkeypatch)

    await stack.authz.revoke_admin(
        CountingSession(), account_id=ACCOUNT, revoked_by=CLI_ACTOR, reason="offboarding"
    )

    assert client.get(SUMMARY_URL).status_code == 401


@pytest.mark.asyncio
async def test_step_up_is_bound_to_the_admin_session(monkeypatch) -> None:
    stack, client, secret, _, login = await _signed_in(monkeypatch)
    headers = _write_headers(login)
    assert client.post(GRANT_URL, json=GRANT_BODY, headers=headers).status_code == 200

    stack.clock.advance(timedelta(minutes=6))
    stale = client.post(GRANT_URL, json=GRANT_BODY, headers=headers)
    verified = client.post(f"{MFA_URL}/verify", json={"code": stack.code(secret)}, headers=headers)
    fresh = client.post(GRANT_URL, json=GRANT_BODY, headers=headers)

    assert stale.status_code == 401 and stale.json()["detail"] == {"code": "step_up_required"}
    assert verified.status_code == 200
    assert fresh.status_code == 200


AUDIT_URLS = [
    "/api/v2/admin/audit",
    "/api/v2/admin/audit/verify",
    "/api/v2/admin/audit/export?since=2026-01-01T00:00:00Z&until=2026-12-31T00:00:00Z&reason=audit",
]


@pytest.mark.parametrize("url", AUDIT_URLS)
@pytest.mark.asyncio
async def test_a_chat_token_of_an_admin_is_rejected_on_every_audit_route(monkeypatch, url) -> None:
    stack = Stack(monkeypatch)
    await stack.enroll_factor()
    client = stack.client()

    chat = client.get(url, headers={"Authorization": "Bearer chat-access-token"})
    anonymous = client.get(url)

    assert chat.status_code == 403
    assert anonymous.status_code == 401


@pytest.mark.parametrize("url", AUDIT_URLS)
@pytest.mark.asyncio
async def test_an_admin_session_reaches_the_audit_routes(monkeypatch, url) -> None:
    _, client, _, _, _ = await _signed_in(monkeypatch)

    assert client.get(url).status_code == 200


@pytest.mark.asyncio
async def test_audit_export_needs_a_fresh_step_up_on_the_admin_session(monkeypatch) -> None:
    stack, client, secret, _, login = await _signed_in(monkeypatch)
    export = AUDIT_URLS[2]
    assert client.get(export).status_code == 200

    stack.clock.advance(timedelta(minutes=6))
    stale = client.get(export)
    client.post(
        f"{MFA_URL}/verify",
        json={"code": stack.code(secret)},
        headers=_write_headers(login),
    )

    assert stale.status_code == 401 and stale.json()["detail"] == {"code": "step_up_required"}
