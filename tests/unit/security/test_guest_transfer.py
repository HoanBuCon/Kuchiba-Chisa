"""IAM-008: a guest's threads move to an account only with both verified credentials."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field

import pytest
import pytest_asyncio
from account_fakes import (
    FakeDbSession,
    InMemoryAccountRepository,
    OutboxSender,
    make_dispatcher,
    make_service,
    token_from_email,
)
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.application.dependencies import (
    get_account_auth_service,
    get_account_email_dispatcher,
    get_guest_thread_transfer_service,
)
from app.application.security.anonymous_session import AnonymousWebSessionService
from app.application.security.guest_transfer import GuestThreadTransferService
from app.infrastructure.cache.redis.redis_service import redis_service
from app.infrastructure.database.engine import get_db_session
from app.infrastructure.security.jwt_authenticator import jwt_authenticator
from app.interface.api.routes import auth
from app.shared.utils.user_identity import normalize_user_id_str

PASSWORD = "correct horse battery"
WEB = {"X-Chisa-Client": "web"}
URL = "/api/v1/auth/guest-transfer"
GUEST_TOKEN_MINUTES = 60


@dataclass
class _Thread:
    owner: str
    is_guest: bool
    channel: str = "web"


@dataclass
class FakeThreadTransfer:
    """Mirrors the store's UPDATE predicate: owner, guest flag and web channel."""

    threads: list[_Thread] = field(default_factory=list)

    async def move_guest_threads(self, guest_owner: str, account_owner: str) -> int:
        moved = [
            t for t in self.threads if t.owner == guest_owner and t.is_guest and t.channel == "web"
        ]
        for thread in moved:
            thread.owner, thread.is_guest = account_owner, False
        return len(moved)


def _guest() -> dict:
    session = AnonymousWebSessionService(jwt_authenticator, GUEST_TOKEN_MINUTES).issue()
    return {"token": session.access_token, "owner": normalize_user_id_str(session.subject_id)}


@pytest_asyncio.fixture
async def env(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[dict]:
    async def unlimited(**_: object) -> tuple[bool, int, float]:
        return True, 10, 0.0

    monkeypatch.setattr(redis_service, "consume_token_bucket", unlimited)
    repo, outbox, store = InMemoryAccountRepository(), OutboxSender(), FakeThreadTransfer()
    app = FastAPI()
    app.include_router(auth.router, prefix="/api/v1")

    async def fake_session() -> AsyncIterator[FakeDbSession]:
        yield FakeDbSession()

    app.dependency_overrides[get_db_session] = fake_session
    app.dependency_overrides[get_account_auth_service] = lambda: make_service(repo)
    app.dependency_overrides[get_account_email_dispatcher] = lambda: make_dispatcher(
        outbox, "https://chisa.example.test"
    )
    app.dependency_overrides[get_guest_thread_transfer_service] = lambda: (
        GuestThreadTransferService(store)
    )
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="https://testserver"
    ) as client:
        yield {"client": client, "repo": repo, "outbox": outbox, "store": store}


async def _account_token(env: dict, email: str = "senpai@example.com") -> tuple[str, str]:
    client = env["client"]
    credentials = {"email": email, "password": PASSWORD}
    await client.post("/api/v1/auth/register", json=credentials, headers=WEB)
    token = token_from_email(env["outbox"].sent[-1])
    await client.post("/api/v1/auth/verify-email", json={"token": token}, headers=WEB)
    login = (await client.post("/api/v1/auth/login", json=credentials, headers=WEB)).json()
    return login["access_token"], login["subject_id"]


def _call(env: dict, access_token: str, guest_token: str, headers: dict | None = None):
    sent = WEB if headers is None else headers
    return env["client"].post(
        URL,
        json={"guest_token": guest_token},
        headers={**sent, "Authorization": f"Bearer {access_token}"},
    )


@pytest.mark.asyncio
async def test_consenting_account_takes_over_the_guest_thread_and_clears_the_flag(env) -> None:
    access, subject = await _account_token(env)
    guest = _guest()
    env["store"].threads.append(_Thread(guest["owner"], True))

    response = await _call(env, access, guest["token"])

    assert response.status_code == 200
    assert response.json() == {"moved": 1}
    thread = env["store"].threads[0]
    assert thread.owner == normalize_user_id_str(subject)
    assert thread.is_guest is False


@pytest.mark.asyncio
async def test_repeating_the_transfer_moves_nothing(env) -> None:
    access, _ = await _account_token(env)
    guest = _guest()
    env["store"].threads.append(_Thread(guest["owner"], True))

    await _call(env, access, guest["token"])
    again = await _call(env, access, guest["token"])

    assert again.json() == {"moved": 0}


@pytest.mark.asyncio
async def test_another_guests_thread_is_never_moved(env) -> None:
    access, _ = await _account_token(env)
    mine, theirs = _guest(), _guest()
    env["store"].threads.extend([_Thread(mine["owner"], True), _Thread(theirs["owner"], True)])

    await _call(env, access, mine["token"])

    assert env["store"].threads[1].owner == theirs["owner"]
    assert env["store"].threads[1].is_guest is True


@pytest.mark.asyncio
async def test_a_member_thread_is_not_moved_even_with_a_matching_owner(env) -> None:
    access, _ = await _account_token(env)
    guest = _guest()
    env["store"].threads.append(_Thread(guest["owner"], is_guest=False))

    assert (await _call(env, access, guest["token"])).json() == {"moved": 0}


@pytest.mark.asyncio
async def test_forged_or_account_tokens_are_not_a_guest_session(env) -> None:
    access, _ = await _account_token(env)

    forged = await _call(env, access, "not-a-real-token-at-all")
    account_as_guest = await _call(env, access, access)

    assert forged.status_code == 400
    assert account_as_guest.status_code == 400


@pytest.mark.asyncio
async def test_a_guest_cannot_receive_threads(env) -> None:
    guest = _guest()

    response = await _call(env, guest["token"], guest["token"])

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_missing_client_header_or_bearer_is_refused(env) -> None:
    access, _ = await _account_token(env)
    guest = _guest()

    assert (await _call(env, access, guest["token"], headers={})).status_code == 403
    anonymous = await env["client"].post(URL, json={"guest_token": guest["token"]}, headers=WEB)
    assert anonymous.status_code == 401
