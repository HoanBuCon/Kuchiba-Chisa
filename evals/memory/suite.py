"""Runs the selected scenarios in order, one at a time, and builds the report."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime

from evals.gates import evaluate_memory_gates
from evals.memory.backend import MemoryBackend
from evals.memory.dataset import MemorySet, Scenario
from evals.memory.judge import ProbeJudge
from evals.memory.report import MemoryReport
from evals.memory.runner import TurnSpend, run_scenario
from evals.memory.scoring import Outcome, ProbeRecord, summarize


def _unrun(scenario: Scenario, reason: str) -> list[ProbeRecord]:
    return [
        ProbeRecord(
            scenario_id=scenario.id,
            category=scenario.category.value,
            step_id=step_id,
            kind="probe",
            outcome=Outcome.SKIPPED,
            detail=reason,
        )
        for step_id in scenario.probe_ids
    ]


async def run_suite(  # noqa: PLR0913 - everything the run depends on is passed in, nothing global
    backend: MemoryBackend,
    dataset: MemorySet,
    scenarios: Sequence[Scenario],
    judge: ProbeJudge | None,
    spend: TurnSpend,
    *,
    run_id: str,
    target: str,
    dry_run: bool,
) -> MemoryReport:
    # Sequential on purpose: one background worker, a budget cap and rate limits.
    records: list[ProbeRecord] = []
    halted: str | None = None
    for scenario in scenarios:
        if halted is not None:
            records += _unrun(scenario, "budget cap reached")
            continue
        run = await run_scenario(backend, scenario, judge, spend, run_id)
        records += run.records
        halted = run.halted
    summary = summarize(records)
    return MemoryReport(
        dataset_version=dataset.dataset_version,
        target=target,
        generated_at=datetime.now(UTC).isoformat(timespec="seconds"),
        dry_run=dry_run,
        judged=judge is not None,
        summary=summary,
        gates=evaluate_memory_gates(summary.overall, summary.by_category),
        records=records,
        spent_usd_estimate=spend.tracker.spent_usd,
        halted=halted,
        unverified_scenarios=sorted(s.id for s in scenarios if not s.verified),
    )
