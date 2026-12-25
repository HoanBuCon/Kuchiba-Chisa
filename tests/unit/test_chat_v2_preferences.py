"""`/api/v2/me/preferences`: memory off erases, guests never turn it on (MEM-006)."""

from datetime import UTC, datetime
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.application.dependencies import get_memory_policy_service
from app.config.settings import settings
from app.domain.value_objects.principal import PrincipalContext
from app.infrastructure.database.engine import get_db_session
from app.interface.api.dependencies.security import get_current_principal
from tests.unit.v2_router_support import mount_v2


def _principal(authentication: str) -> PrincipalContext:
    return PrincipalContext(
        subject_id="user-1",
        tenant_id=None,
        channel_id=None,
        source="web",
        kind="user",
        scopes=frozenset({"chat:write"}),
        authentication=authentication,
    )


class Session:
    def __init__(self) -> None:
        self.commits = 0

    async def commit(self) -> None:
        self.commits += 1


class Policy:
    def __init__(self, enabled: bool, retention_days: int | None = None) -> None:
        self.enabled = enabled
        self.retention_days = retention_days
        self.updates: list[dict] = []

    async def get(self, session, user_id, *, is_guest):
        enabled = self.enabled and not is_guest
        return SimpleNamespace(
            long_term_memory_enabled=enabled,
            retention_days=self.retention_days if enabled else None,
            consented_at=datetime(2026, 12, 1, tzinfo=UTC) if enabled else None,
        )

    async def update(self, session, user_id, *, enabled, retention_days):
        self.updates.append({"enabled": enabled, "retention_days": retention_days})
        self.enabled, self.retention_days = enabled, retention_days
        return await self.get(session, user_id, is_guest=False)


def _client(monkeypatch, authentication: str, policy: Policy) -> tuple[TestClient, Session]:
    monkeypatch.setattr(settings, "CHAT_V2_ENABLED", True)
    session = Session()
    app = FastAPI()
    mount_v2(app)
    app.dependency_overrides[get_current_principal] = lambda: _principal(authentication)
    app.dependency_overrides[get_db_session] = lambda: session
    app.dependency_overrides[get_memory_policy_service] = lambda: policy
    return TestClient(app), session


def test_member_reads_default_on_memory(monkeypatch) -> None:
    client, _ = _client(monkeypatch, "account", Policy(True, 365))

    body = client.get("/api/v2/me/preferences").json()

    assert body["memory_enabled"] is True
    assert body["retention_days"] == 365


def test_guest_reads_memory_off(monkeypatch) -> None:
    client, _ = _client(monkeypatch, "anonymous", Policy(True, 365))

    assert client.get("/api/v2/me/preferences").json()["memory_enabled"] is False


def test_guest_cannot_turn_memory_on(monkeypatch) -> None:
    policy = Policy(False)
    client, _ = _client(monkeypatch, "anonymous", policy)

    response = client.put("/api/v2/me/preferences", json={"memory_enabled": True})

    assert response.status_code == 403
    assert policy.updates == []


def test_member_turning_memory_off_erases_through_the_policy(monkeypatch) -> None:
    policy = Policy(True, 365)
    client, session = _client(monkeypatch, "account", policy)

    response = client.put("/api/v2/me/preferences", json={"memory_enabled": False})

    assert response.status_code == 200
    assert policy.updates == [{"enabled": False, "retention_days": None}]
    assert response.json()["memory_enabled"] is False
    assert session.commits == 1


def test_enabling_defaults_the_retention(monkeypatch) -> None:
    policy = Policy(False)
    client, _ = _client(monkeypatch, "account", policy)

    client.put("/api/v2/me/preferences", json={"memory_enabled": True})

    assert policy.updates == [{"enabled": True, "retention_days": 365}]


def test_unknown_fields_are_rejected(monkeypatch) -> None:
    client, _ = _client(monkeypatch, "account", Policy(True, 365))

    assert client.put("/api/v2/me/preferences", json={"role": "admin"}).status_code == 422
