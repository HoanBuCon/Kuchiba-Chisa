"""The bot learns only whether a Discord user is linked and their mode ceiling (IAM-009)."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.application.dependencies import get_authz_service
from app.application.security.authz_service import DiscordIdentity
from app.domain.models.rbac import ROLE_PERMISSIONS, Role, guest_permissions
from app.domain.value_objects.principal import PrincipalContext
from app.infrastructure.database.engine import get_db_session
from app.interface.api.dependencies.security import get_current_principal
from app.interface.api.routes import discord_identity

DISCORD_USER_ID = "1234567890"


def _principal(authentication: str = "workload", scopes=("chat:write",)) -> PrincipalContext:
    return PrincipalContext(
        subject_id=DISCORD_USER_ID,
        tenant_id="guild-1",
        channel_id="channel-1",
        source="discord",
        kind="workload" if authentication == "workload" else "user",
        scopes=frozenset(scopes),
        authentication=authentication,
    )


class _Service:
    def __init__(self, identity: DiscordIdentity) -> None:
        self.identity = identity
        self.asked: list[str] = []

    async def discord_identity(self, _session, discord_user_id: str) -> DiscordIdentity:
        self.asked.append(discord_user_id)
        return self.identity


def _client(identity: DiscordIdentity, principal: PrincipalContext) -> tuple[TestClient, _Service]:
    service = _Service(identity)
    app = FastAPI()
    app.include_router(discord_identity.router, prefix="/api/v2")
    app.dependency_overrides[get_current_principal] = lambda: principal
    app.dependency_overrides[get_authz_service] = lambda: service
    app.dependency_overrides[get_db_session] = lambda: None
    return TestClient(app), service


UNLINKED = DiscordIdentity(linked=False, permissions=guest_permissions())
MEMBER = DiscordIdentity(linked=True, permissions=ROLE_PERMISSIONS[Role.MEMBER])
CHIA_CON = DiscordIdentity(linked=True, permissions=ROLE_PERMISSIONS[Role.CHIA_CON])


def test_unlinked_user_is_reported_unlinked_with_advanced_ceiling() -> None:
    client, service = _client(UNLINKED, _principal())

    response = client.get("/api/v2/me/discord-link")

    assert response.status_code == 200
    assert response.json() == {"linked": False, "mode_ceiling": "advanced"}
    assert service.asked == [DISCORD_USER_ID]


def test_linked_member_has_advanced_ceiling() -> None:
    client, _ = _client(MEMBER, _principal())

    assert client.get("/api/v2/me/discord-link").json() == {
        "linked": True,
        "mode_ceiling": "advanced",
    }


def test_linked_chia_con_has_agentic_ceiling() -> None:
    client, _ = _client(CHIA_CON, _principal())

    assert client.get("/api/v2/me/discord-link").json() == {
        "linked": True,
        "mode_ceiling": "agentic",
    }


def test_answer_exposes_only_the_two_fields() -> None:
    client, _ = _client(CHIA_CON, _principal())

    body = client.get("/api/v2/me/discord-link").json()

    assert set(body) == {"linked", "mode_ceiling"}


@pytest.mark.parametrize("authentication", ["account", "anonymous"])
def test_only_the_bot_workload_may_ask(authentication: str) -> None:
    client, service = _client(CHIA_CON, _principal(authentication))

    assert client.get("/api/v2/me/discord-link").status_code == 403
    assert service.asked == []


def test_a_token_without_the_chat_scope_is_refused() -> None:
    client, service = _client(CHIA_CON, _principal(scopes=("community:write",)))

    assert client.get("/api/v2/me/discord-link").status_code == 403
    assert service.asked == []
