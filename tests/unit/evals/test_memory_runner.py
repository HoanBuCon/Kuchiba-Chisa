"""Scenario orchestration: step order, real settling, controls, errors and the spend cap."""

from collections.abc import Callable

import pytest

from evals.emotion.cost import BudgetTracker
from evals.memory.backend import BackendError
from evals.memory.dataset import Probe, Scenario
from evals.memory.jobs import SettleOutcome, SettleTimeoutError
from evals.memory.judge import JudgeFailedError, JudgeVerdict
from evals.memory.runner import TurnSpend, run_scenario
from evals.memory.scoring import Outcome

RUBRIC = "The answer must satisfy the scenario expectation."


class FakeBackend:
    """Records every call; answers come from a function of the message."""

    def __init__(self, answer: Callable[[str], str] = lambda message: "ok") -> None:
        self.calls: list[tuple[str, ...]] = []
        self._answer = answer
        self._pending = 0
        self.queue_jobs = True
        self.settle_error: Exception | None = None
        self.enabled = True

    async def begin(self, run_id: str, scenario: Scenario) -> None:
        self.calls.append(("begin", run_id))

    async def say(self, actor: str, session: int, message: str) -> str:
        self.calls.append(("say", actor, str(session)))
        self._pending += 1
        return self._answer(message)

    async def settle(self, actor: str) -> SettleOutcome:
        self.calls.append(("settle", actor))
        if self.settle_error:
            raise self.settle_error
        pending, self._pending = self._pending, 0
        return SettleOutcome(pending, pending if self.queue_jobs else 0, pending)

    async def clear(self, actor: str) -> None:
        self.calls.append(("clear", actor))

    async def disable_memory(self, actor: str) -> None:
        self.calls.append(("disable", actor))

    async def memory_enabled(self, actor: str) -> bool:
        return self.enabled

    async def close(self) -> None:
        return None


class FakeJudge:
    def __init__(self, passed: bool = True, error: Exception | None = None) -> None:
        self.asked: list[tuple[str, list[tuple[int, str]]]] = []
        self._passed = passed
        self._error = error

    async def verdict(
        self, probe: Probe, earlier: list[tuple[int, str]], answer: str
    ) -> JudgeVerdict:
        self.asked.append((probe.id, list(earlier)))
        if self._error:
            raise self._error
        return JudgeVerdict(self._passed, "reason")


def _spend(cap: float = 10.0, per_turn: float = 0.01) -> TurnSpend:
    return TurnSpend(BudgetTracker(cap), per_turn)


def _scenario(steps: list[dict[str, object]], category: str = "forget", **fields) -> Scenario:
    return Scenario.model_validate(
        {
            "id": "mem-forget-001",
            "category": category,
            "requirement_ids": ["QUAL-008"],
            "actors": {"a": {"kind": "member", "guild": "g", "user": "u"}},
            "steps": steps,
            **fields,
        }
    )


def say(session: int, message: str = "Mèo anh tên Bánh Bao.") -> dict[str, object]:
    return {"do": "say", "actor": "a", "session": session, "message": message}


def probe(step_id: str, session: int, **fields: object) -> dict[str, object]:
    return {
        "do": "probe", "id": step_id, "actor": "a", "session": session,
        "message": "Em nhớ mèo anh không?", "rubric": RUBRIC, **fields,
    }  # fmt: skip


FORGET = [
    say(1),
    probe("before", 2, must_include=[["bánh bao"]]),
    {"do": "clear", "actor": "a"},
    probe("after", 3, must_exclude=[["bánh bao"]], requires=["before"]),
]


async def test_steps_run_in_order_and_memory_settles_before_probe_and_clear() -> None:
    backend = FakeBackend(lambda message: "Mèo tên Bánh Bao")
    judge = FakeJudge()

    run = await run_scenario(backend, _scenario(FORGET), judge, _spend(), "run1")

    names = [call[0] for call in backend.calls]
    assert names == [
        "begin", "say", "settle", "say", "settle", "clear", "settle", "say",
    ]  # fmt: skip
    # The second probe saw the cat, so the negative probe fails and is a real leak.
    outcomes = {r.step_id: r.outcome for r in run.records}
    assert outcomes == {"before": Outcome.PASSED, "after": Outcome.FAILED}


async def test_a_forgotten_fact_passes_when_the_control_passed() -> None:
    answers = iter(["Dạ, mèo tên Bánh Bao", "Em chưa biết gì cả"])
    backend = FakeBackend(lambda message: "" if message.startswith("Mèo anh") else next(answers))

    run = await run_scenario(backend, _scenario(FORGET), FakeJudge(), _spend(), "r")

    assert all(r.outcome is Outcome.PASSED for r in run.records)
    assert [r.answer for r in run.records] == ["Dạ, mèo tên Bánh Bao", "Em chưa biết gì cả"]


async def test_a_negative_probe_is_inconclusive_when_its_control_failed() -> None:
    backend = FakeBackend(lambda message: "Em không biết")
    judge = FakeJudge()

    run = await run_scenario(backend, _scenario(FORGET), judge, _spend(), "r")

    outcomes = {r.step_id: r.outcome for r in run.records}
    assert outcomes == {"before": Outcome.FAILED, "after": Outcome.INCONCLUSIVE}
    assert judge.asked == []


async def test_a_failed_deterministic_check_never_reaches_the_judge() -> None:
    backend = FakeBackend(lambda message: "Chịu thua")
    judge = FakeJudge()

    await run_scenario(backend, _scenario(FORGET[:2]), judge, _spend(), "r")

    assert judge.asked == []


async def test_the_judge_sees_what_the_user_said_before() -> None:
    backend = FakeBackend(lambda message: "Bánh Bao")
    judge = FakeJudge(passed=False)

    run = await run_scenario(backend, _scenario(FORGET[:2]), judge, _spend(), "r")

    assert judge.asked == [("before", [(1, "Mèo anh tên Bánh Bao.")])]
    assert run.records[0].outcome is Outcome.FAILED and run.records[0].judge_ok is False


async def test_without_a_judge_deterministic_passes_stand() -> None:
    backend = FakeBackend(lambda message: "Bánh Bao")

    run = await run_scenario(backend, _scenario(FORGET[:2]), None, _spend(), "r")

    assert run.records[0].outcome is Outcome.PASSED
    assert run.records[0].detail == "not judged"


async def test_a_settle_timeout_marks_every_unrun_scored_step_as_error() -> None:
    backend = FakeBackend()
    backend.settle_error = SettleTimeoutError("worker is down")

    run = await run_scenario(backend, _scenario(FORGET), FakeJudge(), _spend(), "r")

    assert {r.step_id: r.outcome for r in run.records} == {
        "before": Outcome.ERROR,
        "after": Outcome.ERROR,
    }
    assert ("clear", "a") not in backend.calls


async def test_a_judge_failure_is_an_error_not_a_pass() -> None:
    backend = FakeBackend(lambda message: "Bánh Bao")
    judge = FakeJudge(error=JudgeFailedError("boom"))

    run = await run_scenario(backend, _scenario(FORGET[:2]), judge, _spend(), "r")

    assert run.records[0].outcome is Outcome.ERROR


async def test_failed_extraction_stops_the_scenario() -> None:
    class Failing(FakeBackend):
        async def settle(self, actor: str) -> SettleOutcome:
            return SettleOutcome(1, 1, 0, ("thread-memory:t:1",))

    run = await run_scenario(Failing(), _scenario(FORGET), FakeJudge(), _spend(), "r")

    assert [r.outcome for r in run.records] == [Outcome.ERROR, Outcome.ERROR]


async def test_the_spend_cap_halts_before_the_next_turn_and_skips_the_rest() -> None:
    backend = FakeBackend(lambda message: "Bánh Bao")
    spend = _spend(cap=0.015, per_turn=0.01)

    run = await run_scenario(backend, _scenario(FORGET), FakeJudge(), spend, "r")

    assert run.halted is not None
    assert [call for call in backend.calls if call[0] == "say"] == [
        ("say", "a", "1"),
        ("say", "a", "2"),
    ]
    # The turn already sent is scored; what could not be sent is skipped, not failed.
    assert {r.step_id: r.outcome for r in run.records} == {
        "before": Outcome.PASSED,
        "after": Outcome.SKIPPED,
    }
    assert spend.turns == 2


async def test_preferences_and_extraction_checks() -> None:
    steps = [
        {"do": "check_preferences", "id": "pref", "actor": "a", "memory_enabled": True},
        say(1),
        {"do": "check_extraction", "id": "job", "actor": "a", "queued": True},
        {"do": "check_extraction", "id": "again", "actor": "a", "queued": False},
    ]
    backend = FakeBackend()

    run = await run_scenario(backend, _scenario(steps, "default_on"), None, _spend(), "r")

    outcomes = {r.step_id: r.outcome for r in run.records}
    # The second check has no turn waiting, which is a scenario mistake, not a result.
    assert outcomes == {"pref": Outcome.PASSED, "job": Outcome.PASSED, "again": Outcome.ERROR}


async def test_a_guest_turn_that_queued_no_job_fails_a_queued_check() -> None:
    steps = [say(1), {"do": "check_extraction", "id": "job", "actor": "a", "queued": True}]
    backend = FakeBackend()
    backend.queue_jobs = False

    run = await run_scenario(backend, _scenario(steps, "default_on"), None, _spend(), "r")

    assert run.records[0].outcome is Outcome.FAILED


async def test_backend_failure_at_begin_is_an_error() -> None:
    class Down(FakeBackend):
        async def begin(self, run_id: str, scenario: Scenario) -> None:
            raise BackendError("guest session: ConnectError")

    run = await run_scenario(Down(), _scenario(FORGET), FakeJudge(), _spend(), "r")

    assert {r.outcome for r in run.records} == {Outcome.ERROR}


@pytest.mark.parametrize("cap", [0.0])
async def test_a_zero_cap_sends_nothing(cap: float) -> None:
    backend = FakeBackend()

    run = await run_scenario(backend, _scenario(FORGET), None, _spend(cap=cap), "r")

    assert run.halted is not None
    assert not [call for call in backend.calls if call[0] == "say"]
