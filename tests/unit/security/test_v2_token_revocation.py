"""A revoked account token stops working on every `/api/v2` owner route (IAM-003, IAM-010)."""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest
from admission_fakes import AllowAllAdmission
from authz_fakes import NOW, FakeRepo, MemoryCache, RecordingAudit
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.application.dependencies import (
    get_authz_service,
    get_chat_admission_control,
    get_manage_personal_memory_use_case,
    get_memory_policy_service,
)
from app.application.security.authz_service import AuthzService
from app.config.settings import settings
from app.domain.models.rbac import AccountStatus
from app.domain.value_objects.principal import PrincipalContext
from app.infrastructure.database.engine import get_db_session
from app.interface.api.dependencies.security import get_current_principal
from tests.unit.v2_router_support import mount_v2, use_runtime

ACCOUNT_ID = uuid.uuid4()
CURRENT_VERSION = 2
ROUTES = ("/api/v2/me/memory/items", "/api/v2/threads", "/api/v2/me/preferences")


def _account(authz_ver: int) -> PrincipalContext:
    return PrincipalContext(
        subject_id=str(ACCOUNT_ID),
        tenant_id=None,
        channel_id=None,
        source="web",
        kind="user",
        scopes=frozenset({"chat:write"}),
        authentication="account",
        authz_ver=authz_ver,
    )


GUEST = PrincipalContext(
    subject_id="guest-1",
    tenant_id=None,
    channel_id=None,
    source="web",
    kind="user",
    scopes=frozenset({"chat:write"}),
    authentication="anonymous",
)
BOT = PrincipalContext(
    subject_id="3001",
    tenant_id=None,
    channel_id=None,
    source="discord",
    kind="workload",
    scopes=frozenset({"chat:write"}),
    authentication="workload",
)


class _Threads:
    async def list_for(self, owner, limit):
        return []


class _Memories:
    async def list_items(self, owner, limit, offset):
        return []


class _Policy:
    async def get(self, session, user_id, *, is_guest):
        return SimpleNamespace(
            long_term_memory_enabled=False, retention_days=None, consented_at=None
        )


@pytest.fixture(autouse=True)
def _chat_v2(monkeypatch) -> None:
    async def get_runtime():
        return SimpleNamespace(threads=_Threads())

    use_runtime(monkeypatch, get_runtime)
    monkeypatch.setattr(settings, "CHAT_V2_ENABLED", True)


def _client(principal: PrincipalContext, repo: FakeRepo) -> TestClient:
    service = AuthzService(
        repo_factory=lambda session: repo,
        cache=MemoryCache(),
        audit=RecordingAudit(),
        clock=lambda: NOW,
    )
    app = FastAPI()
    mount_v2(app)
    overrides = app.dependency_overrides
    overrides[get_current_principal] = lambda: principal
    overrides[get_authz_service] = lambda: service
    overrides[get_chat_admission_control] = AllowAllAdmission
    overrides[get_db_session] = lambda: None
    overrides[get_manage_personal_memory_use_case] = _Memories
    overrides[get_memory_policy_service] = _Policy
    return TestClient(app)


def _repo(status: AccountStatus = AccountStatus.ACTIVE) -> FakeRepo:
    repo = FakeRepo(status)
    repo.authz_ver = CURRENT_VERSION
    return repo


@pytest.mark.parametrize("route", ROUTES)
def test_token_older_than_the_account_authority_is_rejected(route: str) -> None:
    response = _client(_account(CURRENT_VERSION - 1), _repo()).get(route)

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"


@pytest.mark.parametrize("status", [AccountStatus.DELETED, AccountStatus.SUSPENDED])
@pytest.mark.parametrize("route", ROUTES)
def test_inactive_account_is_rejected(route: str, status: AccountStatus) -> None:
    response = _client(_account(CURRENT_VERSION), _repo(status)).get(route)

    assert response.status_code == 401


@pytest.mark.parametrize("route", ROUTES)
def test_current_token_still_works(route: str) -> None:
    assert _client(_account(CURRENT_VERSION), _repo()).get(route).status_code == 200


@pytest.mark.parametrize("principal", [GUEST, BOT], ids=["guest", "workload"])
@pytest.mark.parametrize("route", ROUTES)
def test_credentials_without_an_account_token_are_not_looked_up(
    route: str, principal: PrincipalContext
) -> None:
    repo = _repo()
    repo.known = False

    assert _client(principal, repo).get(route).status_code == 200
