"""v2 evaluation target: SSE parsing, page ids, and the server's abstention signal."""

import json

import httpx
import pytest

from evals.dataset import Category, GoldenCase, Language, Turn
from evals.targets import HttpChatV2Target, TargetError, pages_from_v2_events, parse_sse
from tests.support.eval_fakes import sse_body

CASE = GoldenCase(
    id="lore-001",
    category=Category.LORE_SINGLE_HOP,
    language=Language.VI,
    turns=(Turn(message="Hỏi một"), Turn(message="Hỏi hai")),
    expected_facts=(("a",),),
)


def _client(completed: dict) -> tuple[httpx.AsyncClient, list]:
    bodies = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("anonymous-session"):
            return httpx.Response(200, json={"access_token": "t"})
        bodies.append(json.loads(request.content))
        events = [
            ("turn.started", {"thread_id": "th-1"}),
            ("evidence.added", {"evidence_id": "kb:v1:quests:7"}),
            ("evidence.added", {"evidence_id": "wiki:9:abc"}),
            ("evidence.added", {"evidence_id": "wiki:7:def"}),
        ]
        if completed:
            events.append(("turn.completed", completed))
        return httpx.Response(200, text=sse_body(*events))

    transport = httpx.MockTransport(handler)
    return httpx.AsyncClient(transport=transport, base_url="http://test"), bodies


def test_pages_keep_rank_order_without_duplicates() -> None:
    ids = ["kb:2026.11.03-4:quests:7", "wiki:9:abc", "wiki:7:def", "wiki:9:xyz:2", "other"]

    assert pages_from_v2_events(ids) == (7, 9)


def test_sse_is_parsed_in_order() -> None:
    text = sse_body(("a", {"x": 1}), ("b", {"y": 2}))

    assert parse_sse(text) == [("a", {"x": 1}), ("b", {"y": 2})]


async def test_answer_keeps_one_thread_and_reads_status() -> None:
    client, bodies = _client({"response": "Đáp.", "status": "answered", "citations": []})

    observation = await HttpChatV2Target(client).answer(CASE)

    assert "thread_id" not in bodies[0]
    assert bodies[1]["thread_id"] == "th-1"
    assert observation.answer == "Đáp."
    assert observation.abstained is False
    assert observation.evidence_pages == (7, 9)


async def test_server_abstention_is_read_from_the_status() -> None:
    client, _ = _client({"response": "Em chưa...", "status": "no_evidence", "citations": []})

    assert (await HttpChatV2Target(client).answer(CASE)).abstained is True


async def test_listed_answer_is_not_an_abstention() -> None:
    client, _ = _client({"response": "- A", "status": "listed", "citations": []})

    assert (await HttpChatV2Target(client).answer(CASE)).abstained is False


async def test_turn_without_completion_is_a_target_error() -> None:
    client, _ = _client({})

    with pytest.raises(TargetError):
        await HttpChatV2Target(client).answer(CASE)


async def test_session_rate_limit_is_waited_out_not_reported_as_an_error(monkeypatch) -> None:
    sessions = []
    waits = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("anonymous-session"):
            sessions.append(1)
            if len(sessions) < 3:
                return httpx.Response(429, headers={"retry-after": "2"})
            return httpx.Response(200, json={"access_token": "t"})
        return httpx.Response(
            200,
            text=sse_body(
                ("turn.started", {"thread_id": "th"}),
                ("turn.completed", {"status": "answered"}),
            ),
        )

    async def fake_sleep(seconds: float) -> None:
        waits.append(seconds)

    monkeypatch.setattr("evals.targets.asyncio.sleep", fake_sleep)
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://test")
    async with client:
        observation = await HttpChatV2Target(client).answer(CASE)

    assert len(sessions) == 3 and waits == [2.0, 2.0]
    assert observation.raw["status"] == "answered"


async def test_step_events_are_kept_as_tool_and_status_pairs() -> None:
    steps = [
        ("agent.step", {"step": 1, "tool": "retrieve", "status": "done", "message": "m"}),
        ("agent.step", {"step": 2, "tool": "web", "status": "skipped", "message": "m"}),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("anonymous-session"):
            return httpx.Response(200, json={"access_token": "t"})
        events = [("turn.started", {"thread_id": "th"}), *steps]
        events.append(("turn.completed", {"response": "Đáp.", "status": "answered"}))
        return httpx.Response(200, text=sse_body(*events))

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://test")
    async with client:
        observation = await HttpChatV2Target(client).answer(CASE)

    assert observation.steps == (("retrieve", "done"), ("web", "skipped"))


async def test_turn_requests_carry_the_token_and_fields_in_order() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        started = {"thread_id": "th", "mode_effective": "agentic"}
        events = [("turn.started", started), ("turn.completed", {"status": "answered"})]
        return httpx.Response(200, text=sse_body(*events))

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://test")
    async with client:
        target = HttpChatV2Target(client, bearer_token="chat", mode_override="agentic")
        observation = await target.answer(CASE)

    assert [r.headers["authorization"] for r in requests] == ["Bearer chat"] * 2
    first, second = [json.loads(r.content) for r in requests]
    assert list(first) == ["message", "turn_id", "mode_override"]
    assert list(second) == ["message", "turn_id", "thread_id", "mode_override"]
    assert observation.raw["thread_id"] == "th"
    assert observation.raw["turn_ids"] == [first["turn_id"], second["turn_id"]]


def test_sse_joins_the_data_lines_of_one_event() -> None:
    text = 'event: a\ndata: {"x":\ndata: 1}\n\nevent: b\r\ndata:{"y": 2}\r\n'

    assert parse_sse(text) == [("a", {"x": 1}), ("b", {"y": 2})]


def test_sse_keeps_unicode_line_separators_inside_a_reply() -> None:
    reply = "một\u2028hai"
    text = f"event: a\ndata: {json.dumps({'response': reply}, ensure_ascii=False)}\n\n"

    assert parse_sse(text) == [("a", {"response": reply})]


async def test_every_turn_latency_is_recorded() -> None:
    client, _ = _client({"response": "Đáp.", "status": "answered", "citations": []})

    observation = await HttpChatV2Target(client).answer(CASE)

    latencies = observation.raw["turn_latencies_ms"]
    assert len(latencies) == 2
    assert observation.latency_ms == latencies[-1]
