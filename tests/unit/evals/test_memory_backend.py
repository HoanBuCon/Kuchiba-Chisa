"""HTTP backend over the real v2 routes (mock transport), the judge call and the CLI guards."""

import argparse
import json
from collections.abc import Sequence
from uuid import UUID

import httpx
import jwt
import pytest

from app.shared.utils.user_identity import normalize_user_id
from evals.emotion.cost import FLASH_PRICE, BudgetTracker
from evals.memory import cli, execute
from evals.memory.backend import BackendError, HttpMemoryBackend, fresh_id
from evals.memory.credentials import WorkloadSigner
from evals.memory.dataset import Probe, Scenario
from evals.memory.jobs import JobSnapshot, extraction_key
from evals.memory.judge import JudgeFailedError, LlmProbeJudge, judge_prompt

SIGNER = WorkloadSigner("s" * 40, "issuer", "audience", "HS256", "http://localhost")
RUBRIC = "The answer must satisfy the scenario expectation."
GUEST_SUBJECT = "guest-subject-1"


def _scenario(actors: dict[str, object]) -> Scenario:
    steps = [
        {"do": "say", "actor": label, "session": 1, "message": "Chào em."} for label in actors
    ] + [
        {
            "do": "check_preferences",
            "id": "pref",
            "actor": next(iter(actors)),
            "memory_enabled": True,
        }
    ]
    return Scenario.model_validate(
        {
            "id": "mem-recall-001",
            "category": "recall",
            "requirement_ids": ["QUAL-008"],
            "actors": actors,
            "steps": steps,
        }
    )


class RecordingProbe:
    def __init__(self) -> None:
        self.asked: list[tuple[UUID, tuple[str, ...]]] = []

    async def snapshot(self, principal_id: UUID, keys: Sequence[str]) -> JobSnapshot:
        self.asked.append((principal_id, tuple(keys)))
        return JobSnapshot({key: "succeeded" for key in keys})


class Server:
    def __init__(self, clear_statuses: Sequence[int] = (204,)) -> None:
        self.requests: list[httpx.Request] = []
        self._clear = list(clear_statuses)
        self.threads = 0

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
        if path.endswith("anonymous-session"):
            token = jwt.encode({"sub": GUEST_SUBJECT}, "k" * 32, algorithm="HS256")
            return httpx.Response(200, json={"access_token": token})
        if path == "/api/v2/chat/turns":
            body = json.loads(request.content)
            self.threads += 1
            thread = body.get("thread_id") or f"thread-{self.threads}"
            events = [
                ("turn.started", {"thread_id": thread}),
                ("turn.completed", {"response": "Dạ", "status": "answered", "citations": []}),
            ]
            text = "".join(f"event: {e}\ndata: {json.dumps(d)}\n\n" for e, d in events)
            return httpx.Response(200, text=text)
        if path == "/api/v2/me/channel-memory":
            return httpx.Response(self._clear.pop(0))
        if path == "/api/v2/me/preferences":
            return httpx.Response(200, json={"memory_enabled": request.method == "GET"})
        return httpx.Response(404)


def _backend(server: Server, probe: RecordingProbe) -> HttpMemoryBackend:
    client = httpx.AsyncClient(
        transport=httpx.MockTransport(server.handler), base_url="http://localhost"
    )
    return HttpMemoryBackend.over(client, SIGNER, probe)


def _claims(request: httpx.Request) -> dict[str, object]:
    token = request.headers["authorization"].removeprefix("Bearer ")
    return jwt.decode(
        token, "s" * 40, algorithms=["HS256"], audience="audience", issuer="issuer",
        options={"verify_exp": False, "verify_iat": False},
    )  # fmt: skip


MEMBER = {"a": {"kind": "member", "guild": "g1", "user": "u1"}}


async def test_a_member_turn_is_a_workload_token_for_the_guild_user_and_session_channel() -> None:
    server, probe = Server(), RecordingProbe()
    backend = _backend(server, probe)
    await backend.begin("run", _scenario(MEMBER))

    await backend.say("a", 1, "Chào")
    await backend.say("a", 2, "Chào lại")

    first, second = [r for r in server.requests if r.url.path == "/api/v2/chat/turns"]
    one, two = _claims(first), _claims(second)
    assert one["sub"] == two["sub"] and one["tenant_id"] == two["tenant_id"]
    assert one["channel_id"] != two["channel_id"]
    assert "thread_id" not in json.loads(first.content)


async def test_the_same_user_label_in_two_guilds_is_the_same_user_in_different_guilds() -> None:
    server, probe = Server(), RecordingProbe()
    backend = _backend(server, probe)
    scenario = _scenario(
        {
            "a": {"kind": "member", "guild": "g1", "user": "u1"},
            "b": {"kind": "member", "guild": "g2", "user": "u1"},
            "c": {"kind": "member", "guild": "DM", "user": "u1"},
        }
    )
    await backend.begin("run", scenario)

    for label in "abc":
        await backend.say(label, 1, "Chào")

    claims = [_claims(r) for r in server.requests if r.url.path == "/api/v2/chat/turns"]
    assert len({c["sub"] for c in claims}) == 1
    assert len({c["tenant_id"] for c in claims}) == 3
    assert claims[2]["tenant_id"] is None  # the bot sends no tenant for a direct message


async def test_a_private_channel_member_keeps_one_scoped_channel_across_sessions() -> None:
    server, probe = Server(), RecordingProbe()
    backend = _backend(server, probe)
    private = {"kind": "member", "guild": "g1", "user": "u1", "private": "c1"}
    await backend.begin("run", _scenario({"p": private}))

    await backend.say("p", 1, "Chào")
    await backend.say("p", 2, "Chào lại")
    await backend.settle("p")

    one, two = [_claims(r) for r in server.requests if r.url.path == "/api/v2/chat/turns"]
    assert one["memory_scope"] == one["channel_id"] == two["channel_id"]
    assert one["memory_scope"].isdigit()
    key = f"discord:{one['tenant_id']}:ch:{one['memory_scope']}:{one['sub']}"
    assert probe.asked[0][0] == normalize_user_id(key)


async def test_ids_are_fresh_per_run_and_scenario() -> None:
    assert fresh_id("r1", "s", "u") != fresh_id("r2", "s", "u")
    assert fresh_id("r1", "s", "u") != fresh_id("r1", "t", "u")
    assert fresh_id("r1", "s", "u") == fresh_id("r1", "s", "u")


def test_ids_are_shaped_like_discord_ids_but_never_realistic_ones() -> None:
    for label in ("guild-a", "user-a", "private-a-1"):
        minted = fresh_id("r1", "s", label)
        assert minted.isdecimal() and len(minted) < 17


async def test_settle_waits_on_the_extraction_key_of_each_turn_under_the_guild_member_key() -> None:
    server, probe = Server(), RecordingProbe()
    backend = _backend(server, probe)
    await backend.begin("run", _scenario(MEMBER))
    await backend.say("a", 1, "Chào")
    turn = json.loads([r for r in server.requests if r.url.path.endswith("/turns")][0].content)

    outcome = await backend.settle("a")

    principal, keys = probe.asked[0]
    assert keys == (extraction_key("thread-1", turn["turn_id"]),)
    claims = _claims([r for r in server.requests if r.url.path.endswith("/turns")][0])
    assert principal == normalize_user_id(f"discord:{claims['tenant_id']}:{claims['sub']}")
    assert outcome.queued == 1
    assert (await backend.settle("a")).turns == 0


async def test_a_guest_keeps_one_thread_per_session_and_is_keyed_by_its_subject() -> None:
    server, probe = Server(), RecordingProbe()
    backend = _backend(server, probe)
    await backend.begin("run", _scenario({"g": {"kind": "guest"}}))

    await backend.say("g", 1, "một")
    await backend.say("g", 1, "hai")
    await backend.say("g", 2, "ba")
    await backend.settle("g")

    bodies = [json.loads(r.content) for r in server.requests if r.url.path.endswith("/turns")]
    assert "thread_id" not in bodies[0] and bodies[1]["thread_id"] == "thread-1"
    assert "thread_id" not in bodies[2]
    assert probe.asked[0][0] == normalize_user_id(GUEST_SUBJECT)


async def test_clear_retries_a_pending_erasure_then_succeeds() -> None:
    server = Server(clear_statuses=(202, 202, 204))
    backend = HttpMemoryBackend(
        _backend(server, RecordingProbe())._wire, SIGNER, RecordingProbe(), clear_retry_seconds=0.0
    )
    await backend.begin("run", _scenario(MEMBER))

    await backend.clear("a")

    assert sum(r.url.path == "/api/v2/me/channel-memory" for r in server.requests) == 3


async def test_clear_that_stays_pending_is_an_error() -> None:
    server = Server(clear_statuses=(202,) * 5)
    backend = HttpMemoryBackend(
        _backend(server, RecordingProbe())._wire, SIGNER, RecordingProbe(), clear_retry_seconds=0.0
    )
    await backend.begin("run", _scenario(MEMBER))

    with pytest.raises(BackendError, match="pending"):
        await backend.clear("a")


async def test_preferences_read_and_withdraw() -> None:
    server = Server()
    backend = _backend(server, RecordingProbe())
    await backend.begin("run", _scenario(MEMBER))

    assert await backend.memory_enabled("a") is True
    await backend.disable_memory("a")

    put = [r for r in server.requests if r.method == "PUT"][0]
    assert json.loads(put.content) == {"memory_enabled": False}


class FakeGenerator:
    def __init__(self, parsed: dict[str, object]) -> None:
        self.prompts: list[object] = []
        self._parsed = parsed

    async def generate(self, prompt):  # type: ignore[no-untyped-def]
        from app.domain.interfaces.llm_provider import LLMResponse

        self.prompts.append(prompt)
        return LLMResponse(
            raw_content="{}",
            parsed=self._parsed,
            input_tokens=1000,
            output_tokens=100,
        )


def _probe() -> Probe:
    return Probe.model_validate(
        {"id": "p", "actor": "a", "session": 2, "message": "Mèo tên gì?", "rubric": RUBRIC}
    )


async def test_the_judge_reads_rubric_and_earlier_messages_and_is_charged() -> None:
    generator = FakeGenerator({"passed": True, "reason": "ok"})
    tracker = BudgetTracker(1.0)
    judge = LlmProbeJudge(generator, tracker, FLASH_PRICE)

    verdict = await judge.verdict(_probe(), [(1, "Mèo tên Bánh Bao")], "Bánh Bao")

    sent = json.loads(generator.prompts[0].user_message)
    assert sent["rubric"] == RUBRIC and sent["earlier_user_messages"][0]["session"] == 1
    assert verdict.passed and tracker.spent_usd > 0


async def test_a_malformed_verdict_is_a_failure_of_the_judge() -> None:
    judge = LlmProbeJudge(FakeGenerator({"reason": "x"}), BudgetTracker(1.0), FLASH_PRICE)

    with pytest.raises(JudgeFailedError):
        await judge.verdict(_probe(), [], "a")


def test_the_prompt_asks_for_the_verdict_schema() -> None:
    prompt = judge_prompt(_probe(), [], "a")

    assert prompt.response_schema["required"] == ["passed", "reason"]
    assert prompt.temperature == 0.0


def _args(**fields: object) -> argparse.Namespace:
    base = {
        "scenarios": cli.DEFAULT_PATH, "base_url": None, "category": None, "split": None,
        "limit": None, "verified_only": False, "no_judge": False, "max_usd": 2.0,
        "estimate_only": False, "dry_run": False, "output": None,
    }  # fmt: skip
    return argparse.Namespace(**(base | fields))


def test_estimate_only_prints_the_price_and_calls_nothing(capsys: pytest.CaptureFixture) -> None:
    assert execute.execute(_args(estimate_only=True)) == 0

    out = capsys.readouterr().out
    assert "17 scenarios" in out and "worst case" in out


def test_a_cap_below_the_estimate_refuses_to_start(capsys: pytest.CaptureFixture) -> None:
    assert execute.execute(_args(max_usd=0.01, base_url="http://localhost:8000")) == 2

    assert "Refused" in capsys.readouterr().out


def test_filters_select_by_category_and_limit() -> None:
    dataset = cli.load_memory_set()

    chosen = cli.select_scenarios(dataset, _args(category="forget", limit=2))

    assert [s.category.value for s in chosen] == ["forget", "forget"]


def test_dry_run_plays_the_whole_set_offline(tmp_path, capsys: pytest.CaptureFixture) -> None:  # type: ignore[no-untyped-def]
    code = execute.execute(_args(dry_run=True, output=tmp_path))

    assert code == 0
    report = json.loads(next(tmp_path.glob("*.json")).read_text(encoding="utf-8"))
    assert report["dry_run"] is True and len(report["records"]) == 34
