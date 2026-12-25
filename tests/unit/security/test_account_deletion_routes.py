"""HTTP contract of account deletion: request, 409 at sign-in, cancel (IAM-003)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from urllib.parse import parse_qs, urlsplit

import pytest
import pytest_asyncio
from account_fakes import (
    Clock,
    FakeDbSession,
    FakeJobQueue,
    InMemoryAccountRepository,
    OutboxSender,
    make_dispatcher,
    make_service,
)
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from test_account_routes import FakeGoogleProvider

from app.account_deletion_wiring import get_request_account_deletion_use_case
from app.application.dependencies import (
    get_account_auth_service,
    get_account_email_dispatcher,
    get_authz_service,
    get_chat_admission_control,
    get_google_identity_provider,
    get_memory_policy_service,
)
from app.application.security.authz_service import AuthzService
from app.application.usecases.request_account_deletion import RequestAccountDeletionUseCase
from app.config.settings import settings
from app.domain.models.rbac import AccountAuthzState, AccountStatus
from app.infrastructure.cache.redis.redis_service import redis_service
from app.infrastructure.database.engine import get_db_session
from app.infrastructure.security.password_hasher import PasswordHasher
from app.interface.api.routes import auth
from app.interface.api.routes.v2 import account as account_routes
from app.interface.middlewares.rate_limiter import RateLimitMiddleware

PASSWORD = "correct horse battery"
EMAIL = "senpai@example.test"
WEB = {"X-Chisa-Client": "web"}
APP_URL = "https://chisa.example.test"
CONFIRM = "delete my account"
DELETION = "/api/v2/me/account/deletion"
CANCEL = "/api/v1/auth/deletion/cancel"


class _Authz:
    def __init__(self, repo: InMemoryAccountRepository) -> None:
        self.repo = repo

    async def get_state(self, account_id):
        row = self.repo.accounts.get(account_id)
        if row is None:
            return None
        status = AccountStatus.DELETED if row.deletion_requested_at else AccountStatus.ACTIVE
        return AccountAuthzState(account_id, status, row.authz_ver, ())


@pytest_asyncio.fixture
async def env(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[SimpleNamespace]:
    monkeypatch.setattr(settings, "PUBLIC_APP_URL", APP_URL)

    async def unlimited(**_: object) -> tuple[bool, int, float]:
        return True, 10, 0.0

    monkeypatch.setattr(redis_service, "consume_token_bucket", unlimited)

    repo = InMemoryAccountRepository(clock=Clock())
    repo.clock.now = datetime.now(UTC)
    accounts = make_service(repo)
    admin = SimpleNamespace(holds_admin_role=AsyncMock(return_value=False))
    cache = SimpleNamespace(
        get=AsyncMock(return_value=None), set=AsyncMock(), invalidate=AsyncMock()
    )
    deletion = RequestAccountDeletionUseCase(
        repo_factory=lambda _: repo,
        account_erasure_factory=lambda _: admin,
        queue=FakeJobQueue(repo),
        password_hasher=PasswordHasher(),
        authz_cache=cache,
        grace=timedelta(days=7),
        worker_lease=timedelta(minutes=5),
        clock=repo.clock,
    )
    authz = AuthzService(
        repo_factory=lambda _: _Authz(repo), cache=cache, audit=SimpleNamespace()
    )
    outbox, google = OutboxSender(), FakeGoogleProvider()

    async def fake_session() -> AsyncIterator[FakeDbSession]:
        yield FakeDbSession()

    app = FastAPI()
    app.add_middleware(RateLimitMiddleware)
    app.include_router(auth.router, prefix="/api/v1")
    app.include_router(account_routes.router, prefix="/api/v2")
    app.include_router(account_routes.auth_router, prefix="/api/v1")
    app.dependency_overrides.update(
        {
            get_db_session: fake_session,
            get_account_auth_service: lambda: accounts,
            get_account_email_dispatcher: lambda: make_dispatcher(outbox),
            get_authz_service: lambda: authz,
            get_request_account_deletion_use_case: lambda: deletion,
            get_google_identity_provider: lambda: google,
            get_chat_admission_control: lambda: SimpleNamespace(),
            get_memory_policy_service: lambda: SimpleNamespace(),
        }
    )
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="https://testserver"
    ) as client:
        yield SimpleNamespace(
            client=client, repo=repo, admin=admin, outbox=outbox, cache=cache, google=google
        )


async def _signed_in(env: SimpleNamespace) -> dict[str, str]:
    accounts = make_service(env.repo)
    await accounts.register(None, EMAIL, PASSWORD)
    next(iter(env.repo.accounts.values())).email_verified = True
    response = await _login(env)
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


async def _login(env: SimpleNamespace):
    return await env.client.post(
        "/api/v1/auth/login", json={"email": EMAIL, "password": PASSWORD}, headers=WEB
    )


async def _request(env, headers, **body):
    payload = {"confirm": CONFIRM, "current_password": PASSWORD, **body}
    return await env.client.post(DELETION, json=payload, headers=headers)


@pytest.mark.asyncio
async def test_request_schedules_mails_and_ends_the_old_session(env) -> None:
    headers = await _signed_in(env)

    response = await _request(env, headers)

    assert response.status_code == 202
    body = response.json()
    assert body["status"] == "scheduled" and body["erase_after"]
    assert response.headers["cache-control"] == "no-store"
    assert "Max-Age=0" in response.headers["set-cookie"]
    [mail] = env.outbox.sent
    assert mail.to == EMAIL and "#" not in mail.text
    env.cache.invalidate.assert_awaited_once()
    # IAM-003: the access token from before the request is dead.
    assert (await _request(env, headers)).status_code == 401
    assert (await env.client.get("/api/v1/auth/me", headers=headers)).status_code == 401


@pytest.mark.asyncio
async def test_reauthentication_failure_is_401(env) -> None:
    headers = await _signed_in(env)

    response = await _request(env, headers, current_password="not the password")

    assert response.status_code == 401
    assert response.json()["detail"] == {"code": "reauth_required"}


@pytest.mark.asyncio
async def test_admin_is_409(env) -> None:
    headers = await _signed_in(env)
    env.admin.holds_admin_role.return_value = True

    response = await _request(env, headers)

    assert response.status_code == 409
    assert response.json()["detail"] == {"code": "admin_role_active"}


@pytest.mark.asyncio
async def test_the_confirmation_phrase_and_a_session_are_required(env) -> None:
    headers = await _signed_in(env)

    assert (await _request(env, headers, confirm="yes")).status_code == 422
    assert (await env.client.post(DELETION, json={"confirm": CONFIRM})).status_code == 401


@pytest.mark.asyncio
async def test_login_answers_409_and_the_token_cancels_once(env) -> None:
    headers = await _signed_in(env)
    await _request(env, headers)

    pending = await _login(env)

    assert pending.status_code == 409
    detail = pending.json()["detail"]
    assert detail["code"] == "account_pending_deletion" and detail["erase_after"]
    assert "chisa_refresh" not in pending.headers.get("set-cookie", "")

    body = {"cancel_token": detail["cancel_token"]}
    restored = await env.client.post(CANCEL, json=body, headers=WEB)
    assert restored.status_code == 200 and restored.json()["access_token"]
    assert "chisa_refresh=" in restored.headers["set-cookie"]
    assert (await env.client.post(CANCEL, json=body, headers=WEB)).status_code == 400
    assert (await env.client.post(CANCEL, json=body)).status_code == 403


@pytest.mark.asyncio
async def test_oauth_callback_hands_the_token_over_in_the_fragment(env) -> None:
    async def sign_in():
        started = await env.client.post("/api/v1/auth/google/start", json={}, headers=WEB)
        state = parse_qs(urlsplit(started.json()["authorization_url"]).query)["state"][0]
        return await env.client.get(f"/api/v1/auth/google/callback?code=good-code&state={state}")

    await sign_in()
    refreshed = await env.client.post("/api/v1/auth/refresh", headers=WEB)
    headers = {"Authorization": f"Bearer {refreshed.json()['access_token']}"}
    assert (await _request(env, headers, current_password=None)).status_code == 202

    response = await sign_in()

    location = urlsplit(response.headers["location"])
    fragment = parse_qs(location.fragment)
    assert response.status_code == 303 and location.query == ""
    assert fragment["auth_error"] == ["account_pending_deletion"]
    assert fragment["cancel_token"][0] and fragment["erase_after"][0]


@pytest.mark.asyncio
async def test_capabilities_announce_account_deletion(env) -> None:
    body = (await env.client.get("/api/v1/auth/capabilities")).json()

    assert body["account_deletion"] is True


def test_cancel_is_rate_limited_like_sign_in() -> None:
    assert CANCEL in RateLimitMiddleware.AUTH_RATE_LIMITED_PATHS
