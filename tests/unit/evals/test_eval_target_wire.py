"""The exact requests and failures of the persona and memory runners on the v2 routes."""

import json
from collections.abc import Callable

import httpx
import pytest

from evals import persona
from evals.memory.backend import BackendError, HttpMemoryBackend
from evals.memory.credentials import WorkloadSigner
from evals.memory.dataset import Scenario
from evals.targets import TargetError

SIGNER = WorkloadSigner("s" * 40, "issuer", "audience", "HS256", "http://localhost")
SCENARIO = {"id": "s1", "group": "daily", "turns": ["một", "hai"], "expect": "warm"}
SESSION_PATH = "/api/v1/auth/anonymous-session"
TURN_PATH = "/api/v2/chat/turns"


def _stream(*events: tuple[str, dict[str, object]]) -> httpx.Response:
    text = "".join(f"event: {e}\ndata: {json.dumps(d)}\n\n" for e, d in events)
    return httpx.Response(200, text=text)


STARTED = ("turn.started", {"thread_id": "th-1", "lane": "fast"})
COMPLETED = ("turn.completed", {"response": "Dạ", "status": "answered", "thread_id": "th-1"})


def _client(
    turn: Callable[[], httpx.Response], session_status: int = 200
) -> tuple[httpx.AsyncClient, list[httpx.Request]]:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == SESSION_PATH:
            return httpx.Response(session_status, json={"access_token": "guest"})
        return turn()

    transport = httpx.MockTransport(handler)
    return httpx.AsyncClient(transport=transport, base_url="http://localhost"), requests


async def test_persona_play_sends_one_session_and_one_thread() -> None:
    client, requests = _client(lambda: _stream(STARTED, COMPLETED))

    sample = await persona._play(client, SCENARIO)

    session, first, second = requests
    assert (session.method, session.url.path, session.content) == ("POST", SESSION_PATH, b"")
    assert "authorization" not in session.headers
    assert first.headers["authorization"] == second.headers["authorization"] == "Bearer guest"
    bodies = [json.loads(first.content), json.loads(second.content)]
    assert list(bodies[0]) == ["message", "turn_id"]
    assert list(bodies[1]) == ["message", "turn_id", "thread_id"]
    assert bodies[1]["thread_id"] == "th-1"
    assert (sample["reply"], sample["status"], sample["lane"]) == ("Dạ", "answered", "fast")


async def test_persona_turn_without_completion_is_a_failed_sample() -> None:
    client, _ = _client(lambda: _stream(STARTED))

    sample = await persona._play(client, SCENARIO)

    assert (sample["reply"], sample["status"], sample["lane"]) == ("", "failed", "fast")


async def test_persona_does_not_wait_out_a_session_rate_limit() -> None:
    client, requests = _client(lambda: _stream(STARTED, COMPLETED), session_status=429)

    with pytest.raises(TargetError, match="HTTPStatusError"):
        await persona._play(client, SCENARIO)

    assert len(requests) == 1


async def test_persona_turn_http_error_stops_the_play() -> None:
    client, requests = _client(lambda: httpx.Response(500))

    with pytest.raises(TargetError, match="HTTPStatusError"):
        await persona._play(client, SCENARIO)

    assert len(requests) == 2


def _member_scenario() -> Scenario:
    actors = {"a": {"kind": "member", "guild": "g1", "user": "u1"}}
    steps = [
        {"do": "say", "actor": "a", "session": 1, "message": "Chào em."},
        {"do": "check_preferences", "id": "pref", "actor": "a", "memory_enabled": True},
    ]
    fields = {"id": "mem-recall-001", "category": "recall", "requirement_ids": ["QUAL-008"]}
    return Scenario.model_validate({**fields, "actors": actors, "steps": steps})


async def _member_backend(client: httpx.AsyncClient) -> HttpMemoryBackend:
    backend = HttpMemoryBackend.over(client, SIGNER, jobs=None)  # type: ignore[arg-type]
    await backend.begin("run", _member_scenario())
    return backend


@pytest.mark.parametrize(
    ("response", "message"),
    [
        (httpx.Response(500), "turn: HTTPStatusError"),
        (httpx.Response(200, text="event: a\ndata: {\n\n"), "turn: JSONDecodeError"),
        (_stream(STARTED), "turn did not complete"),
        (_stream(COMPLETED), "turn.started carried no thread id"),
    ],
)
async def test_memory_turn_failures_keep_their_message(
    response: httpx.Response, message: str
) -> None:
    client, _ = _client(lambda: response)
    backend = await _member_backend(client)

    with pytest.raises(BackendError) as caught:
        await backend.say("a", 1, "Chào")

    assert str(caught.value) == message


async def test_memory_preference_calls_keep_their_shape_and_message() -> None:
    client, requests = _client(lambda: httpx.Response(500))
    backend = await _member_backend(client)

    with pytest.raises(BackendError) as caught:
        await backend.disable_memory("a")

    assert str(caught.value) == "PUT /api/v2/me/preferences: HTTPStatusError"
    assert requests[0].content == b'{"memory_enabled":false}'
