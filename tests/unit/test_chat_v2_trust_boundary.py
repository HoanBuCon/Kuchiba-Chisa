"""v2 owner routes refuse a workload aimed at a web account; a failed stream refunds quota."""

from dataclasses import replace
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.application.chat_turns import EVENT_COMPLETED, TurnEvent
from app.application.dependencies import (
    get_chat_admission_control,
    get_clear_user_memory_use_case,
    get_human_check,
    get_manage_personal_memory_use_case,
    get_memory_policy_service,
)
from app.application.security.chat_admission import WorkloadTargetDeniedError
from app.config.settings import settings
from app.domain.models.rbac import guest_permissions
from app.domain.models.thread import ChatMode, Thread
from app.domain.services.chisa_voice import TURN_FAILED
from app.domain.value_objects.principal import PrincipalContext
from app.infrastructure.database.engine import get_db_session
from app.interface.api.dependencies.security import (
    get_current_principal,
    get_effective_permissions,
)
from app.interface.api.routes import v2
from app.interface.api.routes.v2 import common
from app.interface.api.routes.v2 import turns as turns_router
from tests.unit.v2_router_support import mount_v2, use_runtime

WEB_ACCOUNT = str(uuid4())
DISCORD_USER = "discord-user-1"
SOME_ID = str(uuid4())
# Signed links authorise by their URL signature, and the ceiling is channel config, not owner data.
NO_BOUNDARY_ROUTES = {
    "/images/{sha256}",
    "/uploads/{relative_path:path}",
    "/channels/mode-ceiling",
}


class Admission:
    """Treats WEB_ACCOUNT as a registered account and records refunds."""

    def __init__(self) -> None:
        self.refunds = []

    async def ensure_workload_target_allowed(self, session, principal, target):
        if principal.kind == "workload" and target == WEB_ACCOUNT:
            raise WorkloadTargetDeniedError

    async def refund(self, reservation):
        self.refunds.append(reservation)


class Threads:
    def __init__(self, owned=None) -> None:
        self.owned = owned
        self.turn_reads = []

    async def get(self, thread_id, owner):
        return self.owned

    async def list_for(self, owner, limit):
        return []

    async def recent_turns(self, thread_id, limit):
        self.turn_reads.append(thread_id)
        return []


class Turns:
    def __init__(self, failure=None) -> None:
        self.failure = failure

    async def run(self, request):
        if self.failure:
            raise self.failure
        yield TurnEvent(EVENT_COMPLETED, {"response": "ok"})


class Ceilings:
    async def get(self, guild_id, channel_id):
        return None


class HumanCheckDenied:
    enforced = True

    async def verify(self, token, ip):
        return False


def _principal(subject, *, workload, anonymous=False) -> PrincipalContext:
    return PrincipalContext(
        subject_id=subject,
        tenant_id=None,
        channel_id=None,
        source="discord" if workload else "web",
        kind="workload" if workload else "user",
        scopes=frozenset({"chat:write"}),
        authentication="workload" if workload else ("anonymous" if anonymous else "account"),
    )


class Harness:
    def __init__(self, monkeypatch, principal, threads=None, turns=None) -> None:
        self.admission = Admission()
        self.threads = threads or Threads()
        self.admitted = []
        runtime = SimpleNamespace(
            threads=self.threads, turns=turns or Turns(), channel_ceilings=Ceilings()
        )

        async def get_runtime():
            return runtime

        async def admitted(admission, principal, http_request=None):
            self.admitted.append(principal)
            return "reservation"

        use_runtime(monkeypatch, get_runtime)
        monkeypatch.setattr(turns_router, "admit_chat", admitted)
        monkeypatch.setattr(settings, "CHAT_V2_ENABLED", True)
        app = FastAPI()
        mount_v2(app)
        overrides = app.dependency_overrides
        overrides[get_current_principal] = lambda: principal
        overrides[get_effective_permissions] = guest_permissions
        overrides[get_chat_admission_control] = lambda: self.admission
        overrides[get_db_session] = lambda: None
        overrides[get_human_check] = HumanCheckDenied
        overrides[get_manage_personal_memory_use_case] = lambda: SimpleNamespace()
        overrides[get_memory_policy_service] = lambda: SimpleNamespace()
        overrides[get_clear_user_memory_use_case] = lambda: SimpleNamespace()
        self.client = TestClient(app, raise_server_exceptions=False)


def _turn(**extra) -> dict:
    return {"message": "hi", "turn_id": str(uuid4()), **extra}


OWNER_ROUTES = [
    ("POST", "/chat/turns", _turn()),
    ("GET", "/threads", None),
    ("POST", "/threads", {}),
    ("GET", f"/threads/{SOME_ID}", None),
    ("GET", f"/threads/{SOME_ID}/turns", None),
    ("PATCH", f"/threads/{SOME_ID}", {"title": "t"}),
    ("DELETE", f"/threads/{SOME_ID}", None),
    ("GET", "/me/preferences", None),
    ("PUT", "/me/preferences", {"memory_enabled": False}),
    ("DELETE", "/me/channel-memory", None),
    ("PUT", "/me/channel-mode", {"mode": "advanced"}),
    ("GET", "/me/memory/core", None),
    ("PUT", "/me/memory/core", {}),
    ("DELETE", "/me/memory/core", None),
    ("GET", "/me/memory/items", None),
    ("PATCH", f"/me/memory/items/{SOME_ID}", {"content": "x"}),
    ("DELETE", f"/me/memory/items/{SOME_ID}", None),
    ("DELETE", "/me/memory/items", None),
    ("GET", "/me/memory/facts", None),
    ("DELETE", f"/me/memory/facts/{SOME_ID}", None),
]


@pytest.mark.parametrize(("method", "path", "body"), OWNER_ROUTES)
def test_workload_aimed_at_a_web_account_is_refused_on_every_owner_route(
    monkeypatch, method, path, body
) -> None:
    harness = Harness(monkeypatch, _principal(WEB_ACCOUNT, workload=True))

    response = harness.client.request(method, f"/api/v2{path}", json=body)

    assert response.status_code == 403
    assert harness.admitted == []


def test_every_owner_route_is_covered_by_the_boundary_dependency() -> None:
    def depends_on_boundary(dependant) -> bool:
        return dependant.call is common.owner_principal or any(
            depends_on_boundary(child) for child in dependant.dependencies
        )

    unguarded = {
        route.path.removeprefix("/api/v2")
        for router in v2.ROUTERS
        for route in router.routes
        if not depends_on_boundary(route.dependant)
    }

    assert unguarded == NO_BOUNDARY_ROUTES


def test_discord_owners_still_reach_their_own_threads(monkeypatch) -> None:
    harness = Harness(monkeypatch, _principal(DISCORD_USER, workload=True))

    assert harness.client.get("/api/v2/threads").status_code == 200
    assert harness.client.post("/api/v2/chat/turns", json=_turn()).status_code == 200


def test_guild_owner_still_reaches_the_clear_route(monkeypatch) -> None:
    guild_member = replace(
        _principal(DISCORD_USER, workload=True), tenant_id="guild-1", channel_id="channel-1"
    )
    harness = Harness(monkeypatch, guild_member)
    harness.client.app.dependency_overrides[get_clear_user_memory_use_case] = lambda: (
        SimpleNamespace(execute=_completed)
    )

    assert harness.client.delete("/api/v2/me/channel-memory").status_code == 204


async def _completed(session, owner):
    return {"status": "completed"}


def test_unexpected_stream_error_emits_a_fixed_code_and_refunds(monkeypatch, caplog) -> None:
    secret = "postgres password=hunter2"
    harness = Harness(
        monkeypatch,
        _principal("user-1", workload=False),
        turns=Turns(RuntimeError(secret)),
    )

    response = harness.client.post("/api/v2/chat/turns", json=_turn())

    assert "event: turn.failed" in response.text
    assert '"code": "internal_error"' in response.text
    assert TURN_FAILED in response.text
    assert secret not in response.text
    assert harness.admission.refunds == ["reservation"]


def test_unexpected_stream_error_logs_only_the_class_name(monkeypatch, capsys) -> None:
    secret = "postgres password=hunter2"
    harness = Harness(
        monkeypatch, _principal("user-1", workload=False), turns=Turns(RuntimeError(secret))
    )

    harness.client.post("/api/v2/chat/turns", json=_turn())

    captured = capsys.readouterr()
    assert secret not in captured.out + captured.err


def test_a_foreign_thread_id_costs_no_quota(monkeypatch) -> None:
    harness = Harness(monkeypatch, _principal("user-1", workload=False), threads=Threads())

    response = harness.client.post("/api/v2/chat/turns", json=_turn(thread_id=str(uuid4())))

    assert response.status_code == 404
    assert harness.admitted == []
    assert harness.admission.refunds == []


def test_guest_cannot_probe_a_foreign_thread_to_skip_the_human_check(monkeypatch) -> None:
    harness = Harness(
        monkeypatch, _principal("guest-1", workload=False, anonymous=True), threads=Threads()
    )

    response = harness.client.post("/api/v2/chat/turns", json=_turn(thread_id=str(uuid4())))

    assert response.status_code == 403
    assert harness.threads.turn_reads == []


def test_guest_with_an_owned_thread_skips_the_human_check_after_the_first_turn(
    monkeypatch,
) -> None:
    thread = Thread(
        id=uuid4(),
        owner_principal="guest-1",
        channel="web",
        mode=ChatMode.ADVANCED,
        title=None,
        created_at=datetime.now(UTC),
    )
    threads = Threads(owned=thread)

    async def one_turn(thread_id, limit):
        return ["turn"]

    threads.recent_turns = one_turn
    harness = Harness(monkeypatch, _principal("guest-1", workload=False, anonymous=True), threads)

    response = harness.client.post("/api/v2/chat/turns", json=_turn(thread_id=str(thread.id)))

    assert response.status_code == 200
