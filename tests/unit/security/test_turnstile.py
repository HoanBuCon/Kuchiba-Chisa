"""Turnstile human check: adapter, settings, and enforcement on the guarded routes."""

from __future__ import annotations

from collections.abc import AsyncIterator
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
import pytest_asyncio
from account_fakes import (
    FakeDbSession,
    InMemoryAccountRepository,
    OutboxSender,
    make_dispatcher,
    make_service,
)
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError

from app.application.dependencies import (
    get_account_auth_service,
    get_account_email_dispatcher,
    get_human_check,
)
from app.config.settings import Settings, settings
from app.domain.models.rbac import guest_permissions
from app.domain.value_objects.principal import PrincipalContext
from app.infrastructure.cache.redis.redis_service import redis_service
from app.infrastructure.database.engine import get_db_session
from app.infrastructure.security import turnstile
from app.infrastructure.security.turnstile import (
    TURNSTILE_VERIFY_URL,
    NoOpHumanCheck,
    TurnstileHumanCheck,
)
from app.interface.api.dependencies.human_check import ERROR_CODE_HEADER, TURNSTILE_TOKEN_HEADER
from app.interface.api.dependencies.security import (
    get_current_principal,
    get_effective_permissions,
)
from app.interface.api.routes import auth
from app.interface.api.routes.v2 import turns as turns_router
from tests.unit.v2_router_support import mount_v2, use_runtime

SECRET = "0x-turnstile-secret-for-tests-only"
TOKEN = "widget-token-1234"
WEB = {"X-Chisa-Client": "web"}
CREDENTIALS = {"email": "senpai@example.com", "password": "correct horse battery"}


def _check(handler) -> TurnstileHumanCheck:
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return TurnstileHumanCheck(secret_key=SECRET, http_client=client, timeout_seconds=1.0)


class RecordingLog:
    def __init__(self) -> None:
        self.lines: list[str] = []

    def info(self, *args, **kwargs) -> None:
        self.lines.append(repr((args, kwargs)))

    warning = info


# -- adapter ---------------------------------------------------------------


@pytest.mark.asyncio
async def test_success_posts_secret_token_and_remote_ip() -> None:
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["form"] = dict(httpx.QueryParams(request.content.decode()))
        return httpx.Response(200, json={"success": True})

    assert await _check(handler).verify(TOKEN, "203.0.113.9") is True
    assert seen["url"] == TURNSTILE_VERIFY_URL
    assert seen["form"] == {"secret": SECRET, "response": TOKEN, "remoteip": "203.0.113.9"}


@pytest.mark.asyncio
async def test_rejected_token_fails() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"success": False, "error-codes": ["bad-token"]})

    assert await _check(handler).verify(TOKEN, None) is False


@pytest.mark.asyncio
@pytest.mark.parametrize("token", [None, "", "x" * 2049])
async def test_missing_or_oversized_token_never_calls_cloudflare(token) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("siteverify must not be called")

    assert await _check(handler).verify(token, "203.0.113.9") is False


@pytest.mark.asyncio
async def test_timeout_fails_closed() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    assert await _check(handler).verify(TOKEN, None) is False


@pytest.mark.asyncio
async def test_server_error_and_garbage_body_fail_closed() -> None:
    assert await _check(lambda r: httpx.Response(502, text="<html>")).verify(TOKEN, None) is False
    assert await _check(lambda r: httpx.Response(200, text="nope")).verify(TOKEN, None) is False


@pytest.mark.asyncio
async def test_logs_never_contain_token_or_secret(monkeypatch) -> None:
    recorder = RecordingLog()
    monkeypatch.setattr(turnstile, "log", recorder)

    await _check(lambda r: httpx.Response(200, json={"success": True})).verify(TOKEN, "203.0.113.9")
    await _check(lambda r: httpx.Response(200, json={"success": False})).verify(TOKEN, None)

    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    await _check(boom).verify(TOKEN, None)
    assert recorder.lines
    assert all(TOKEN not in line and SECRET not in line for line in recorder.lines)


@pytest.mark.asyncio
async def test_noop_check_always_passes() -> None:
    check = NoOpHumanCheck()

    assert check.enforced is False
    assert await check.verify(None, None) is True


# -- settings --------------------------------------------------------------


def _settings(**overrides) -> Settings:
    return Settings(_env_file=None, **overrides)


def test_disabled_by_default_and_hides_site_key() -> None:
    config = _settings(TURNSTILE_SITE_KEY="site")

    assert config.TURNSTILE_ENABLED is False
    assert config.turnstile_site_key is None


def test_enabling_requires_both_keys() -> None:
    with pytest.raises(ValidationError):
        _settings(TURNSTILE_ENABLED=True, TURNSTILE_SITE_KEY="site")
    with pytest.raises(ValidationError):
        _settings(TURNSTILE_ENABLED=True, TURNSTILE_SECRET_KEY=SECRET)

    keys = {"TURNSTILE_SITE_KEY": "site", "TURNSTILE_SECRET_KEY": SECRET}
    config = _settings(TURNSTILE_ENABLED=True, **keys)
    assert config.turnstile_site_key == "site"


def test_production_rejects_template_turnstile_keys() -> None:
    base = {
        "APP_ENV": "production",
        "SECRET_KEY": "a" * 32,
        "DATABASE_URL": "postgresql+asyncpg://chisa:secret@postgres/chisa_db",
        "JWT_SECRET": "b" * 32,
        "DISCORD_WORKLOAD_JWT_SECRET": "c" * 32,
        "REDIS_PASSWORD": "redis-secret",
        "QDRANT_API_KEY": "qdrant-secret",
        "TURNSTILE_ENABLED": True,
        "TURNSTILE_SITE_KEY": "site",
    }
    with pytest.raises(ValidationError, match="template values"):
        _settings(**base, TURNSTILE_SECRET_KEY="replace_with_turnstile_secret")

    assert _settings(**base, TURNSTILE_SECRET_KEY=SECRET).turnstile_site_key == "site"


# -- guarded auth routes ---------------------------------------------------


class FakeCheck:
    enforced = True

    def __init__(self, accept: bool = True) -> None:
        self.accept = accept
        self.calls: list[tuple[str | None, str | None]] = []

    async def verify(self, token: str | None, remote_ip: str | None) -> bool:
        self.calls.append((token, remote_ip))
        return self.accept


@pytest_asyncio.fixture
async def auth_app(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[dict]:
    async def unlimited(**_: object) -> tuple[bool, int, float]:
        return True, 10, 0.0

    monkeypatch.setattr(redis_service, "consume_token_bucket", unlimited)
    repo, outbox = InMemoryAccountRepository(), OutboxSender()
    dispatcher = make_dispatcher(outbox)
    app = FastAPI()
    app.include_router(auth.router, prefix="/api/v1")

    async def fake_session() -> AsyncIterator[FakeDbSession]:
        yield FakeDbSession()

    app.dependency_overrides[get_db_session] = fake_session
    app.dependency_overrides[get_account_auth_service] = lambda: make_service(repo)
    app.dependency_overrides[get_account_email_dispatcher] = lambda: dispatcher
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="https://testserver") as client:
        yield {"app": app, "client": client}


GUARDED_PATHS = ["register", "login", "password/forgot", "verify-email/resend"]


def _body(path: str) -> dict:
    return CREDENTIALS if path in ("register", "login") else {"email": CREDENTIALS["email"]}


@pytest.mark.asyncio
@pytest.mark.parametrize("path", GUARDED_PATHS)
async def test_disabled_check_does_not_gate_auth_routes(auth_app, path) -> None:
    response = await auth_app["client"].post(f"/api/v1/auth/{path}", json=_body(path), headers=WEB)

    assert response.status_code != 403 or ERROR_CODE_HEADER not in response.headers


@pytest.mark.asyncio
@pytest.mark.parametrize("path", GUARDED_PATHS)
async def test_enabled_check_rejects_missing_token_with_stable_code(auth_app, path) -> None:
    check = FakeCheck(accept=False)
    auth_app["app"].dependency_overrides[get_human_check] = lambda: check

    response = await auth_app["client"].post(f"/api/v1/auth/{path}", json=_body(path), headers=WEB)

    assert response.status_code == 403
    assert response.headers[ERROR_CODE_HEADER] == "human_check_failed"
    assert isinstance(response.json()["detail"], str)


@pytest.mark.asyncio
@pytest.mark.parametrize("path", GUARDED_PATHS)
async def test_enabled_check_passes_a_valid_token_through(auth_app, path) -> None:
    check = FakeCheck(accept=True)
    auth_app["app"].dependency_overrides[get_human_check] = lambda: check

    response = await auth_app["client"].post(
        f"/api/v1/auth/{path}", json=_body(path), headers={**WEB, TURNSTILE_TOKEN_HEADER: TOKEN}
    )

    assert response.status_code != 403 or ERROR_CODE_HEADER not in response.headers
    assert check.calls and check.calls[0][0] == TOKEN
    assert check.calls[0][1]


@pytest.mark.asyncio
async def test_capabilities_expose_the_site_key_only_while_enabled(auth_app, monkeypatch) -> None:
    client = auth_app["client"]
    monkeypatch.setattr(settings, "TURNSTILE_SITE_KEY", "site-key")

    assert (await client.get("/api/v1/auth/capabilities")).json()["turnstile_site_key"] is None

    monkeypatch.setattr(settings, "TURNSTILE_ENABLED", True)
    served = await client.get("/api/v1/auth/capabilities")
    assert served.json()["turnstile_site_key"] == "site-key"


# -- guest first chat turn -------------------------------------------------

GUEST = PrincipalContext(
    subject_id="guest-1",
    tenant_id=None,
    channel_id=None,
    source="web",
    kind="user",
    scopes=frozenset({"chat:write"}),
)
MEMBER = PrincipalContext(
    subject_id="00000000-0000-4000-8000-000000000001",
    tenant_id=None,
    channel_id=None,
    source="web",
    kind="user",
    scopes=frozenset({"chat:write"}),
    authentication="account",
)


class Turns:
    async def run(self, request):
        return
        yield


class Threads:
    def __init__(self, stored: int = 0) -> None:
        self.stored = stored

    async def get(self, thread_id, owner):
        return object()

    async def recent_turns(self, thread_id, limit, *, after_turn=None):
        return [object()] * min(self.stored, limit)


@pytest.fixture
def chat(monkeypatch):
    threads = Threads()

    async def runtime():
        return SimpleNamespace(threads=threads, turns=Turns(), channel_ceilings=None)

    async def admitted(admission, principal, http_request=None):
        return None

    async def no_ceiling(runtime, principal):
        return None

    use_runtime(monkeypatch, runtime)
    monkeypatch.setattr(turns_router, "admit_chat", admitted)
    monkeypatch.setattr(turns_router, "channel_ceiling", no_ceiling)
    monkeypatch.setattr(settings, "CHAT_V2_ENABLED", True)
    app = FastAPI()
    mount_v2(app)
    app.dependency_overrides[get_current_principal] = lambda: GUEST
    app.dependency_overrides[get_effective_permissions] = guest_permissions
    check = FakeCheck(accept=False)
    app.dependency_overrides[get_human_check] = lambda: check
    return SimpleNamespace(client=TestClient(app), app=app, threads=threads, check=check)


def _turn(**extra) -> dict:
    return {"message": "Chisa là ai?", "turn_id": str(uuid4()), **extra}


def test_guest_first_turn_without_thread_needs_a_token(chat) -> None:
    response = chat.client.post("/api/v2/chat/turns", json=_turn())

    assert response.status_code == 403
    assert response.headers[ERROR_CODE_HEADER] == "human_check_failed"


def test_guest_first_turn_in_an_empty_thread_needs_a_token(chat) -> None:
    response = chat.client.post("/api/v2/chat/turns", json=_turn(thread_id=str(uuid4())))

    assert response.status_code == 403


def test_guest_first_turn_with_a_valid_token_is_streamed(chat) -> None:
    chat.check.accept = True

    response = chat.client.post(
        "/api/v2/chat/turns", json=_turn(), headers={TURNSTILE_TOKEN_HEADER: TOKEN}
    )

    assert response.status_code == 200
    assert chat.check.calls[0][0] == TOKEN


def test_later_guest_turns_skip_the_check(chat) -> None:
    chat.threads.stored = 1

    response = chat.client.post("/api/v2/chat/turns", json=_turn(thread_id=str(uuid4())))

    assert response.status_code == 200
    assert chat.check.calls == []


def test_account_sessions_skip_the_check(chat) -> None:
    chat.app.dependency_overrides[get_current_principal] = lambda: MEMBER

    response = chat.client.post("/api/v2/chat/turns", json=_turn())

    assert response.status_code == 200
    assert chat.check.calls == []


def test_disabled_check_never_looks_up_the_thread(chat) -> None:
    chat.app.dependency_overrides[get_human_check] = NoOpHumanCheck
    chat.threads.stored = 0

    assert chat.client.post("/api/v2/chat/turns", json=_turn()).status_code == 200


def test_trusted_proxy_networks_are_parsed_once_per_setting_value(monkeypatch) -> None:
    from app.interface.middlewares import client_ip

    client_ip.clear_trusted_proxy_cache()
    monkeypatch.setattr(settings, "TRUSTED_PROXY_CIDRS", "10.0.0.0/8")

    first = client_ip.parse_trusted_proxy_networks()
    assert client_ip.parse_trusted_proxy_networks() is first

    monkeypatch.setattr(settings, "TRUSTED_PROXY_CIDRS", "192.168.0.0/16")
    assert client_ip.parse_trusted_proxy_networks() is not first
    client_ip.clear_trusted_proxy_cache()
    assert client_ip.parse_trusted_proxy_networks() is not first
