"""Plays one scenario against a backend: ordered steps, real settling, scored probes."""

from __future__ import annotations

import logging
from collections import defaultdict
from dataclasses import dataclass, field

from evals.emotion.cost import BudgetExceededError, BudgetTracker
from evals.memory.backend import BackendError, MemoryBackend
from evals.memory.dataset import (
    CheckExtraction,
    CheckPreferences,
    Clear,
    Probe,
    Say,
    Scenario,
    SetMemory,
    Step,
)
from evals.memory.jobs import SettleOutcome, SettleTimeoutError
from evals.memory.judge import JudgeFailedError, ProbeJudge
from evals.memory.scoring import Outcome, ProbeRecord, deterministic_check

log = logging.getLogger(__name__)
_STEP_ERRORS = (BackendError, SettleTimeoutError, JudgeFailedError)


@dataclass
class TurnSpend:
    """The hard cap: every turn is charged its worst case before it is sent."""

    tracker: BudgetTracker
    per_turn_usd: float
    turns: int = 0

    def before_turn(self) -> None:
        self.tracker.ensure_room()
        self.tracker.spent_usd += self.per_turn_usd
        self.turns += 1


@dataclass
class ScenarioRun:
    records: list[ProbeRecord] = field(default_factory=list)
    halted: str | None = None


class _Play:
    def __init__(
        self,
        backend: MemoryBackend,
        scenario: Scenario,
        judge: ProbeJudge | None,
        spend: TurnSpend,
    ) -> None:
        self._backend = backend
        self._scenario = scenario
        self._judge = judge
        self._spend = spend
        self._earlier: dict[str, list[tuple[int, str]]] = defaultdict(list)
        self.outcomes: dict[str, Outcome] = {}
        self.records: list[ProbeRecord] = []

    async def settle_all(self) -> None:
        for label in self._scenario.actors:
            outcome = await self._backend.settle(label)
            if outcome.failed:
                raise BackendError(f"memory extraction failed for {len(outcome.failed)} turn(s)")

    async def execute(self, step: Step) -> None:
        if isinstance(step, Say):
            await self._say(step)
        elif isinstance(step, Probe):
            await self._probe(step)
        elif isinstance(step, Clear):
            await self.settle_all()
            await self._backend.clear(step.actor)
        elif isinstance(step, SetMemory):
            await self.settle_all()
            await self._backend.disable_memory(step.actor)
        elif isinstance(step, CheckPreferences):
            await self._check_preferences(step)
        else:
            await self._check_extraction(step)

    async def _turn(self, actor: str, session: int, message: str) -> str:
        self._spend.before_turn()
        answer = await self._backend.say(actor, session, message)
        self._earlier[actor].append((session, message))
        return answer

    async def _say(self, step: Say) -> None:
        await self._turn(step.actor, step.session, step.message)

    def _record(  # noqa: PLR0913 - one flat record of a scored step
        self,
        step_id: str,
        kind: str,
        outcome: Outcome,
        *,
        answer: str = "",
        detail: str = "",
        deterministic_ok: bool | None = None,
        judge_ok: bool | None = None,
        gap_seconds: int = 0,
    ) -> None:
        self.outcomes[step_id] = outcome
        self.records.append(
            ProbeRecord(
                scenario_id=self._scenario.id,
                category=self._scenario.category.value,
                step_id=step_id,
                kind=kind,
                outcome=outcome,
                detail=detail,
                answer=answer,
                deterministic_ok=deterministic_ok,
                judge_ok=judge_ok,
                gap_seconds=gap_seconds,
            )
        )

    async def _probe(self, step: Probe) -> None:
        await self.settle_all()
        history = list(self._earlier[step.actor])
        answer = await self._turn(step.actor, step.session, step.message)
        gap = step.gap_seconds
        if any(self.outcomes.get(name) is not Outcome.PASSED for name in step.requires):
            self._record(
                step.id,
                "probe",
                Outcome.INCONCLUSIVE,
                answer=answer,
                gap_seconds=gap,
                detail="its control probe did not pass",
            )
            return
        checked = deterministic_check(step, answer)
        if not checked.ok:
            self._record(
                step.id,
                "probe",
                Outcome.FAILED,
                answer=answer,
                gap_seconds=gap,
                deterministic_ok=False,
                detail=checked.reason,
            )
            return
        if self._judge is None:
            outcome = Outcome.PASSED if checked.constrained else Outcome.SKIPPED
            self._record(
                step.id,
                "probe",
                outcome,
                answer=answer,
                gap_seconds=gap,
                deterministic_ok=True,
                detail="not judged",
            )
            return
        verdict = await self._judge.verdict(step, history, answer)
        self._record(
            step.id,
            "probe",
            Outcome.PASSED if verdict.passed else Outcome.FAILED,
            answer=answer,
            gap_seconds=gap,
            deterministic_ok=True,
            judge_ok=verdict.passed,
            detail=verdict.reason,
        )

    async def _check_preferences(self, step: CheckPreferences) -> None:
        actual = await self._backend.memory_enabled(step.actor)
        outcome = Outcome.PASSED if actual == step.memory_enabled else Outcome.FAILED
        self._record(
            step.id,
            "check",
            outcome,
            deterministic_ok=outcome is Outcome.PASSED,
            detail=f"memory_enabled is {actual}",
        )

    async def _check_extraction(self, step: CheckExtraction) -> None:
        settled: SettleOutcome = await self._backend.settle(step.actor)
        if settled.turns == 0:
            raise BackendError("no turn is waiting to be checked for extraction")
        if settled.failed:
            raise BackendError("memory extraction failed")
        outcome = Outcome.PASSED if (settled.queued > 0) == step.queued else Outcome.FAILED
        self._record(
            step.id,
            "check",
            outcome,
            deterministic_ok=outcome is Outcome.PASSED,
            detail=f"{settled.queued} of {settled.turns} turns queued a job",
        )

    def close_out(self, steps: tuple[Step, ...], reason: Outcome, detail: str) -> None:
        """Every scored step that never ran gets the same outcome, so counts stay honest."""
        for step in steps:
            if (
                isinstance(step, Probe | CheckPreferences | CheckExtraction)
                and step.id not in self.outcomes
            ):
                kind = "probe" if isinstance(step, Probe) else "check"
                self._record(step.id, kind, reason, detail=detail)


async def run_scenario(
    backend: MemoryBackend,
    scenario: Scenario,
    judge: ProbeJudge | None,
    spend: TurnSpend,
    run_id: str,
) -> ScenarioRun:
    play = _Play(backend, scenario, judge, spend)
    run = ScenarioRun()
    try:
        await backend.begin(run_id, scenario)
        for position, step in enumerate(scenario.steps):
            try:
                await play.execute(step)
            except _STEP_ERRORS as error:
                log.warning("Scenario %s stopped at step %d: %s", scenario.id, position, error)
                play.close_out(scenario.steps, Outcome.ERROR, f"{type(error).__name__}: {error}")
                break
    except BudgetExceededError as error:
        run.halted = str(error)
        play.close_out(scenario.steps, Outcome.SKIPPED, "budget cap reached")
    except BackendError as error:
        play.close_out(scenario.steps, Outcome.ERROR, f"{type(error).__name__}: {error}")
    run.records = play.records
    return run
