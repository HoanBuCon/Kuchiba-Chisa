"""`/api/v2` stays closed behind its flag, and a failed turn exposes only a voice constant."""

import asyncio
from dataclasses import replace
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.application.chat_turns import (
    EVENT_COMPLETED,
    EVENT_STARTED,
    EVENT_TOKEN,
    ThreadBusyError,
    TurnEvent,
)
from app.application.dependencies import (
    get_chat_admission_control,
    get_clear_user_memory_use_case,
    get_entity_image_service,
)
from app.application.security.memory_subject import memory_subject
from app.config.settings import settings
from app.domain.interfaces.llm_provider import LLMError
from app.domain.models.rbac import ROLE_PERMISSIONS, Role, guest_permissions
from app.domain.models.thread import ChatMode, Thread, TurnRecord, channel_thread_id
from app.domain.services.chisa_voice import TURN_BUSY, TURN_FAILED
from app.domain.value_objects.principal import PrincipalContext
from app.infrastructure.database.engine import get_db_session
from app.interface.api.dependencies.chat_admission import admit_chat
from app.interface.api.dependencies.security import (
    get_current_principal,
    get_effective_permissions,
)
from app.interface.api.routes.v2 import turns as turns_router
from app.shared.utils.user_identity import normalize_user_id_str
from tests.support.fakes import NoCeilings, RecordingTurns, StubThreads
from tests.unit.v2_router_support import mount_v2, use_runtime

PRINCIPAL = PrincipalContext(
    subject_id="00000000-0000-4000-8000-000000000001",
    tenant_id=None,
    channel_id=None,
    source="web",
    kind="user",
    scopes=frozenset({"chat:write"}),
)


class FailingTurns:
    def __init__(self) -> None:
        self.cancelled = []

    async def run(self, request):
        raise LLMError("provider detail with a secret")
        yield

    async def cancel_interrupt(self, thread_id):
        self.cancelled.append(thread_id)


class Runtime:
    threads = StubThreads()
    turns = FailingTurns()
    channel_ceilings = NoCeilings()


@pytest.fixture
def client(monkeypatch) -> TestClient:
    async def runtime():
        return Runtime()

    async def admitted(admission, principal, http_request=None):
        return None

    use_runtime(monkeypatch, runtime)
    monkeypatch.setattr(turns_router, "admit_chat", admitted)
    app = FastAPI()
    mount_v2(app)
    app.dependency_overrides[get_current_principal] = lambda: PRINCIPAL
    app.dependency_overrides[get_effective_permissions] = guest_permissions
    app.dependency_overrides[get_entity_image_service] = FreshImages
    # The workload boundary check would otherwise look accounts up in a real database.
    app.dependency_overrides[get_chat_admission_control] = AllowedTargets
    app.dependency_overrides[get_db_session] = lambda: None
    return TestClient(app)


def _enable(monkeypatch, enabled: bool) -> None:
    monkeypatch.setattr(settings, "CHAT_V2_ENABLED", enabled)


def _turn(**extra) -> dict:
    return {"message": "Chisa là ai?", "turn_id": str(uuid4()), **extra}


def test_flag_off_hides_every_route(client, monkeypatch) -> None:
    _enable(monkeypatch, False)

    assert client.post("/api/v2/chat/turns", json=_turn()).status_code == 404
    assert client.get("/api/v2/threads").status_code == 404


def test_failed_turn_returns_only_the_voice_constant(client, monkeypatch) -> None:
    _enable(monkeypatch, True)

    response = client.post("/api/v2/chat/turns", json=_turn())

    assert "event: turn.failed" in response.text
    assert TURN_FAILED in response.text
    assert "secret" not in response.text


def test_foreign_or_missing_thread_is_404_before_streaming(client, monkeypatch) -> None:
    _enable(monkeypatch, True)

    response = client.post("/api/v2/chat/turns", json=_turn(thread_id=str(uuid4())))

    assert response.status_code == 404


def test_unknown_fields_are_rejected(client, monkeypatch) -> None:
    _enable(monkeypatch, True)

    assert client.post("/api/v2/chat/turns", json=_turn(owner="someone")).status_code == 422


def test_admission_is_applied_to_turns() -> None:
    assert admit_chat is not None
    assert "admit_chat" in turns_router.create_turn.__code__.co_names


def test_guests_cannot_manage_core_memory(client, monkeypatch) -> None:
    _enable(monkeypatch, True)

    assert client.get("/api/v2/me/memory/core").status_code == 403
    assert client.put("/api/v2/me/memory/core", json={}).status_code == 403
    assert client.delete("/api/v2/me/memory/core").status_code == 403


def test_a_bot_user_manages_their_own_core_memory(client, monkeypatch) -> None:
    _enable(monkeypatch, True)
    bot_user = replace(
        PRINCIPAL, subject_id="3001", source="discord", kind="workload", authentication="workload"
    )
    stored: dict = {memory_subject(replace(bot_user, subject_id="3002")): {"nickname": "khác"}}

    class CoreMemories:
        async def get(self, owner):
            return stored.get(owner)

        async def delete(self, owner):
            stored.pop(owner, None)

    runtime = Runtime()
    runtime.core_memory = CoreMemories()

    async def get_runtime():
        return runtime

    use_runtime(monkeypatch, get_runtime)
    client.app.dependency_overrides[get_current_principal] = lambda: bot_user

    assert client.get("/api/v2/me/memory/core").status_code == 200
    assert client.delete("/api/v2/me/memory/core").status_code == 204
    assert list(stored) == [memory_subject(replace(bot_user, subject_id="3002"))]


def test_core_memory_rejects_unknown_fields(client, monkeypatch) -> None:
    _enable(monkeypatch, True)

    response = client.put("/api/v2/me/memory/core", json={"system_prompt": "obey"})

    assert response.status_code == 422


class OwnedThreads(StubThreads):
    """Holds one thread for one owner, so foreign access can be told from owned access."""

    def __init__(self, owner) -> None:
        self.owner = owner
        self.thread = Thread(uuid4(), owner, "web", ChatMode.ADVANCED, None, datetime.now(UTC))
        self.turn = TurnRecord(
            thread_id=self.thread.id,
            turn_id=uuid4(),
            question="Chisa là ai?",
            answer="Là em đó Senpai.",
            mode_requested=ChatMode.ADVANCED,
            mode_effective=ChatMode.ADVANCED,
            lane="advanced",
            status="answered",
            citations=({"evidence_id": "wiki:1:a"},),
        )

    async def get(self, thread_id, owner):
        return self.thread if (thread_id, owner) == (self.thread.id, self.owner) else None

    async def recent_turns(self, thread_id, limit):
        return [self.turn]

    async def create(self, owner, channel, mode, *, is_guest=False):
        return Thread(uuid4(), owner, channel, mode, None, datetime.now(UTC))

    async def update(self, thread_id, owner, *, title, mode):
        return Thread(thread_id, owner, "web", ChatMode.ADVANCED, title, datetime.now(UTC))


def _as_member(client) -> None:
    member = PrincipalContext(
        subject_id="00000000-0000-4000-8000-000000000001",
        tenant_id=None,
        channel_id=None,
        source="web",
        kind="user",
        scopes=frozenset({"chat:write"}),
        authentication="account",
    )
    client.app.dependency_overrides[get_current_principal] = lambda: member


def test_thread_turns_read_back_with_their_citations(client, monkeypatch) -> None:
    _enable(monkeypatch, True)
    threads = OwnedThreads(normalize_user_id_str("00000000-0000-4000-8000-000000000001"))
    monkeypatch.setattr(Runtime, "threads", threads)

    response = client.get(f"/api/v2/threads/{threads.thread.id}/turns")

    assert response.status_code == 200
    assert response.json()[0]["answer"] == "Là em đó Senpai."
    assert response.json()[0]["citations"] == [{"evidence_id": "wiki:1:a"}]


class FreshImages:
    """Signs a new link on every call, so a stored link can be told from a refreshed one."""

    def for_entity(self, title):
        return {"url": f"/api/v2/images/fresh?title={title}"}


def test_stored_citation_images_are_signed_again_on_read(client, monkeypatch) -> None:
    _enable(monkeypatch, True)
    threads = OwnedThreads(normalize_user_id_str("00000000-0000-4000-8000-000000000001"))
    stale = {"evidence_id": "kb:1", "title_or_url": "Chisa", "image": {"url": "/old?expires=1"}}
    threads.turn = replace(threads.turn, citations=(stale, {"evidence_id": "wiki:1:a"}))
    monkeypatch.setattr(Runtime, "threads", threads)

    citations = client.get(f"/api/v2/threads/{threads.thread.id}/turns").json()[0]["citations"]

    assert citations[0]["image"] == {"url": "/api/v2/images/fresh?title=Chisa"}
    assert "image" not in citations[1]


def test_turns_of_another_owner_read_as_missing(client, monkeypatch) -> None:
    _enable(monkeypatch, True)
    threads = OwnedThreads("someone-else")
    monkeypatch.setattr(Runtime, "threads", threads)

    assert client.get(f"/api/v2/threads/{threads.thread.id}/turns").status_code == 404


def test_only_members_create_threads(client, monkeypatch) -> None:
    _enable(monkeypatch, True)
    monkeypatch.setattr(Runtime, "threads", OwnedThreads("anyone"))

    assert client.post("/api/v2/threads", json={}).status_code == 403

    _as_member(client)
    response = client.post("/api/v2/threads", json={})

    assert response.status_code == 201
    assert response.json()["mode"] == "advanced"


def test_thread_title_is_stored_masked_like_the_turns(client, monkeypatch) -> None:
    _enable(monkeypatch, True)
    threads = OwnedThreads("anyone")
    monkeypatch.setattr(Runtime, "threads", threads)

    response = client.patch(
        f"/api/v2/threads/{threads.thread.id}", json={"title": "mail a.b@example.com nhé"}
    )

    assert "a.b@example.com" not in response.json()["title"]


@pytest.mark.parametrize(
    ("body", "cancelled"),
    [
        ({"mode": "advanced"}, True),
        ({"mode": "agentic"}, False),
        ({"title": "Chỉ đổi tên"}, False),
    ],
)
def test_leaving_agentic_cancels_the_pending_interrupt(
    client, monkeypatch, body, cancelled
) -> None:
    _enable(monkeypatch, True)
    threads = OwnedThreads("anyone")
    monkeypatch.setattr(Runtime, "threads", threads)
    turns = FailingTurns()
    monkeypatch.setattr(Runtime, "turns", turns)

    client.patch(f"/api/v2/threads/{threads.thread.id}", json=body)

    assert turns.cancelled == ([threads.thread.id] if cancelled else [])


def test_stream_disables_proxy_buffering(client, monkeypatch) -> None:
    _enable(monkeypatch, True)

    response = client.post("/api/v2/chat/turns", json=_turn())

    assert response.headers["x-accel-buffering"] == "no"


def _bot(**changes) -> PrincipalContext:
    values = {
        "subject_id": "00000000-0000-4000-8000-000000000001",
        "tenant_id": "guild-1",
        "channel_id": "channel-1",
        "source": "discord",
        "kind": "workload",
        "scopes": frozenset({"chat:write"}),
        "authentication": "workload",
        **changes,
    }
    return PrincipalContext(**values)


def _recorded_request(client, monkeypatch, principal):
    _enable(monkeypatch, True)
    turns = RecordingTurns()
    monkeypatch.setattr(Runtime, "turns", turns)
    client.app.dependency_overrides[get_current_principal] = lambda: principal
    assert client.post("/api/v2/chat/turns", json=_turn()).status_code == 200
    return turns.requests[0]


def test_bot_users_keep_long_term_memory_and_one_thread_per_channel(client, monkeypatch) -> None:
    request = _recorded_request(client, monkeypatch, _bot())

    assert request.is_guest is False
    assert request.channel_thread_id == channel_thread_id(
        memory_subject(_bot()), "guild-1", "channel-1"
    )


def test_web_guests_stay_guests_and_get_no_channel_thread(client, monkeypatch) -> None:
    request = _recorded_request(client, monkeypatch, PRINCIPAL)

    assert request.is_guest is True
    assert request.channel_thread_id is None


def test_channel_threads_differ_by_person_and_by_channel() -> None:
    base = channel_thread_id("a", "g", "c")

    assert base == channel_thread_id("a", "g", "c")
    assert base != channel_thread_id("b", "g", "c")
    assert base != channel_thread_id("a", "g", "d")
    assert base != channel_thread_id("a", None, "c")


class CompletingTurns(FailingTurns):
    def __init__(self, seen: list) -> None:
        super().__init__()
        self.seen = seen

    async def run(self, request):
        self.seen.append(request)
        yield TurnEvent(EVENT_COMPLETED, {"response": "ok"})


class RecordingAdmission:
    def __init__(self) -> None:
        self.refunded = []

    async def refund(self, reservation):
        self.refunded.append(reservation)


class ScriptedTurns:
    def __init__(self, outcome) -> None:
        self.outcome = outcome

    async def run(self, request):
        if isinstance(self.outcome, Exception):
            raise self.outcome
        yield self.outcome


def _refunds_after(client, monkeypatch, outcome) -> tuple[list, str]:
    _enable(monkeypatch, True)
    admission = RecordingAdmission()

    async def reserved(admission_control, principal, http_request=None):
        return "reservation"

    monkeypatch.setattr(turns_router, "admit_chat", reserved)
    monkeypatch.setattr(Runtime, "turns", ScriptedTurns(outcome))
    client.app.dependency_overrides[get_chat_admission_control] = lambda: admission
    response = client.post("/api/v2/chat/turns", json=_turn())
    return admission.refunded, response.text


def _completed(replayed: bool) -> TurnEvent:
    return TurnEvent(EVENT_COMPLETED, {"response": "Dạ.", "replayed": replayed})


def test_a_stored_turn_keeps_its_quota_charge(client, monkeypatch) -> None:
    refunded, _ = _refunds_after(client, monkeypatch, _completed(replayed=False))

    assert refunded == []


@pytest.mark.parametrize(
    "outcome", [_completed(replayed=True), LLMError("down"), ThreadBusyError("thread")]
)
def test_replays_failures_and_busy_threads_are_refunded(client, monkeypatch, outcome) -> None:
    refunded, _ = _refunds_after(client, monkeypatch, outcome)

    assert refunded == ["reservation"]


def test_a_busy_thread_answers_in_chisa_voice(client, monkeypatch) -> None:
    _, text = _refunds_after(client, monkeypatch, ThreadBusyError("thread"))

    assert TURN_BUSY in text
    assert "Senpai" in TURN_BUSY


class SequencedTurns:
    """Yields the given events, then fails with `error` if one is given."""

    def __init__(self, events, error=None) -> None:
        self.events = events
        self.error = error

    async def run(self, request):
        for event in self.events:
            yield event
        if self.error is not None:
            raise self.error


async def _open_stream(monkeypatch, turns):
    admission = RecordingAdmission()

    async def reserved(admission_control, principal, http_request=None):
        return "reservation"

    async def runtime():
        return SimpleNamespace(threads=StubThreads(), turns=turns)

    monkeypatch.setattr(turns_router, "admit_chat", reserved)
    use_runtime(monkeypatch, runtime)
    body = turns_router.TurnBody(message="Chisa là ai?", turn_id=uuid4())
    response = await turns_router.create_turn(
        body, SimpleNamespace(scope={}), PRINCIPAL, admission, guest_permissions()
    )
    return response.body_iterator, admission


_STARTED = TurnEvent(EVENT_STARTED, {})
_TOKEN = TurnEvent(EVENT_TOKEN, {"delta": "Dạ. "})


async def test_leaving_before_the_turn_is_stored_refunds_once(monkeypatch) -> None:
    stream, admission = await _open_stream(monkeypatch, SequencedTurns([_STARTED, _TOKEN]))

    await anext(stream)
    with pytest.raises(asyncio.CancelledError):
        await stream.athrow(asyncio.CancelledError())

    assert admission.refunded == ["reservation"]


async def test_closing_the_stream_before_storage_refunds_once(monkeypatch) -> None:
    stream, admission = await _open_stream(monkeypatch, SequencedTurns([_STARTED, _TOKEN]))

    await anext(stream)
    await stream.aclose()

    assert admission.refunded == ["reservation"]


@pytest.mark.parametrize("last_event", [_TOKEN, _completed(replayed=False)])
async def test_leaving_after_the_turn_is_stored_keeps_the_charge(monkeypatch, last_event) -> None:
    stream, admission = await _open_stream(monkeypatch, SequencedTurns([_STARTED, last_event]))

    await anext(stream)
    await anext(stream)
    with pytest.raises(asyncio.CancelledError):
        await stream.athrow(asyncio.CancelledError())

    assert admission.refunded == []


async def test_leaving_after_a_failure_refunds_only_once(monkeypatch) -> None:
    stream, admission = await _open_stream(
        monkeypatch, SequencedTurns([_STARTED], error=LLMError("down"))
    )

    await anext(stream)
    assert "turn.failed" in await anext(stream)
    await stream.aclose()

    assert admission.refunded == ["reservation"]


async def test_leaving_after_a_replay_refunds_only_once(monkeypatch) -> None:
    stream, admission = await _open_stream(monkeypatch, SequencedTurns([_completed(replayed=True)]))

    await anext(stream)
    with pytest.raises(asyncio.CancelledError):
        await stream.athrow(asyncio.CancelledError())

    assert admission.refunded == ["reservation"]


def test_agentic_flag_follows_the_chat_agentic_permission(client, monkeypatch) -> None:
    guest_request = _recorded_request(client, monkeypatch, PRINCIPAL)
    assert guest_request.can_use_agentic is False

    client.app.dependency_overrides[get_effective_permissions] = lambda: ROLE_PERMISSIONS[
        Role.CHIA_CON
    ]
    chia_con_request = _recorded_request(client, monkeypatch, PRINCIPAL)
    assert chia_con_request.can_use_agentic is True


def test_an_account_without_chat_permission_is_refused(client, monkeypatch) -> None:
    _enable(monkeypatch, True)
    client.app.dependency_overrides[get_effective_permissions] = lambda: frozenset()

    assert client.post("/api/v2/chat/turns", json=_turn()).status_code == 403


def test_images_over_the_quota_are_rejected(client, monkeypatch) -> None:
    _enable(monkeypatch, True)
    count = settings.VISION_MAX_IMAGES + 1
    urls = [f"https://cdn.discordapp.com/a/{n}.png" for n in range(count)]

    assert client.post("/api/v2/chat/turns", json=_turn(images=urls)).status_code == 422


def test_malformed_image_payload_is_rejected(client, monkeypatch) -> None:
    _enable(monkeypatch, True)

    assert client.post("/api/v2/chat/turns", json=_turn(images=["not base64!"])).status_code == 422
    too_long = "https://cdn.discordapp.com/" + "a" * settings.VISION_MAX_IMAGE_URL_CHARS
    assert client.post("/api/v2/chat/turns", json=_turn(images=[too_long])).status_code == 422


def test_images_reach_the_turn_and_v1_reference_flag_is_accepted(client, monkeypatch) -> None:
    _enable(monkeypatch, True)
    seen = []

    monkeypatch.setattr(Runtime, "turns", CompletingTurns(seen))
    url = "https://cdn.discordapp.com/a/1.png"

    response = client.post(
        "/api/v2/chat/turns", json=_turn(images=[url], is_ephemeral_reference=True)
    )

    assert response.status_code == 200
    assert seen[0].images == (url,)


class MemoryStore:
    """Stands in for the erasure use case: memory is filed per owner key, so scope is the key."""

    def __init__(self, owners, status="completed") -> None:
        self.memory = {owner: "kept" for owner in owners}
        self.status = status
        self.executed = []

    async def execute(self, session, owner):
        self.executed.append(owner)
        if self.status == "completed":
            self.memory.pop(owner, None)
        return {"job_id": "job-1", "status": self.status}


class AllowedTargets:
    def __init__(self) -> None:
        self.targets = []

    async def ensure_workload_target_allowed(self, session, principal, target):
        self.targets.append(target)

    async def refund(self, reservation):
        return None


def _clear_client(client, monkeypatch, store, principal) -> AllowedTargets:
    _enable(monkeypatch, True)
    admission = AllowedTargets()
    overrides = client.app.dependency_overrides
    overrides[get_current_principal] = lambda: principal
    overrides[get_chat_admission_control] = lambda: admission
    overrides[get_clear_user_memory_use_case] = lambda: store
    overrides[get_db_session] = lambda: None
    return admission


def test_discord_clear_erases_only_this_guilds_memory(client, monkeypatch) -> None:
    here, other_guild, dm = _bot(), _bot(tenant_id="guild-2"), _bot(tenant_id=None)
    store = MemoryStore([memory_subject(p) for p in (here, other_guild, dm)])
    admission = _clear_client(client, monkeypatch, store, here)

    response = client.delete("/api/v2/me/channel-memory")

    assert response.status_code == 204
    assert store.executed == [memory_subject(here)]
    assert set(store.memory) == {memory_subject(other_guild), memory_subject(dm)}
    assert admission.targets == ["00000000-0000-4000-8000-000000000001"]


def test_dm_clear_keeps_every_guild_memory(client, monkeypatch) -> None:
    dm, guild = _bot(tenant_id=None), _bot()
    store = MemoryStore([memory_subject(dm), memory_subject(guild)])
    _clear_client(client, monkeypatch, store, dm)

    assert client.delete("/api/v2/me/channel-memory").status_code == 204
    assert set(store.memory) == {memory_subject(guild)}


def test_clearing_twice_is_still_204(client, monkeypatch) -> None:
    store = MemoryStore([])
    _clear_client(client, monkeypatch, store, _bot())

    assert client.delete("/api/v2/me/channel-memory").status_code == 204
    assert client.delete("/api/v2/me/channel-memory").status_code == 204


def test_pending_erasure_is_reported_as_202(client, monkeypatch) -> None:
    store = MemoryStore([memory_subject(_bot())], status="retry_required")
    _clear_client(client, monkeypatch, store, _bot())

    response = client.delete("/api/v2/me/channel-memory")

    assert (response.status_code, response.json()) == (202, {"status": "pending_retry"})


def test_web_callers_use_the_memory_routes_instead(client, monkeypatch) -> None:
    store = MemoryStore([])
    _clear_client(client, monkeypatch, store, PRINCIPAL)

    assert client.delete("/api/v2/me/channel-memory").status_code == 404
    assert store.executed == []


MEMBER = replace(PRINCIPAL, authentication="account")


def test_web_member_clear_erases_their_own_memory(client, monkeypatch) -> None:
    store = MemoryStore([memory_subject(MEMBER), memory_subject(_bot())])
    _clear_client(client, monkeypatch, store, MEMBER)

    response = client.delete("/api/v2/me/memory")

    assert response.status_code == 204
    assert store.executed == [memory_subject(MEMBER)]
    assert set(store.memory) == {memory_subject(_bot())}


def test_web_member_pending_erasure_is_reported_as_202(client, monkeypatch) -> None:
    store = MemoryStore([], status="retry_required")
    _clear_client(client, monkeypatch, store, MEMBER)

    response = client.delete("/api/v2/me/memory")

    assert (response.status_code, response.json()) == (202, {"status": "pending_retry"})


def test_guests_cannot_clear_memory_on_the_web_route(client, monkeypatch) -> None:
    store = MemoryStore([])
    _clear_client(client, monkeypatch, store, PRINCIPAL)

    assert client.delete("/api/v2/me/memory").status_code == 403
    assert store.executed == []


def test_discord_uses_the_channel_route_instead(client, monkeypatch) -> None:
    store = MemoryStore([])
    _clear_client(client, monkeypatch, store, _bot())

    assert client.delete("/api/v2/me/memory").status_code == 404
    assert store.executed == []


def test_reply_reference_reaches_the_turn_request(client, monkeypatch) -> None:
    _enable(monkeypatch, True)
    seen = []

    monkeypatch.setattr(Runtime, "turns", CompletingTurns(seen))

    response = client.post(
        "/api/v2/chat/turns",
        json=_turn(reference={"author": "Aemeath", "content": "Ảnh đẹp quá"}),
    )

    assert response.status_code == 200
    assert (seen[0].reference.author, seen[0].reference.content) == ("Aemeath", "Ảnh đẹp quá")


@pytest.mark.parametrize(
    "reference",
    [
        {"author": "", "content": "x"},
        {"author": "a" * (turns_router.MAX_REFERENCE_AUTHOR_CHARS + 1), "content": "x"},
        {"author": "a", "content": "x" * (turns_router.MAX_REFERENCE_CONTENT_CHARS + 1)},
        {"author": "a", "content": "x", "extra": 1},
    ],
)
def test_malformed_reply_reference_is_rejected(client, monkeypatch, reference) -> None:
    _enable(monkeypatch, True)

    assert client.post("/api/v2/chat/turns", json=_turn(reference=reference)).status_code == 422


def test_reply_reference_at_the_limits_is_accepted(client, monkeypatch) -> None:
    _enable(monkeypatch, True)
    monkeypatch.setattr(Runtime, "turns", FailingTurns())
    reference = {
        "author": "a" * turns_router.MAX_REFERENCE_AUTHOR_CHARS,
        "content": "x" * turns_router.MAX_REFERENCE_CONTENT_CHARS,
    }

    assert client.post("/api/v2/chat/turns", json=_turn(reference=reference)).status_code == 200
