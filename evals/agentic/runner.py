"""Run the Agentic cases (and an Advanced baseline), meter spend, and build the gate report."""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from evals.agentic.cost import SpendCap, case_worst_usd
from evals.agentic.metrics import AgenticMetrics, Grounding, compute_metrics
from evals.dataset import GoldenCase, GoldenSet
from evals.gates import (
    AGENTIC_TURN_COST_CEILING_USD,
    GateResult,
    evaluate_agentic_gates,
)
from evals.runner import Report, run_golden_set
from evals.scoring import CaseResult, Status
from evals.targets import EvalTarget

EVALUATOR_VERSION = "evals-agentic-1.0.0"
BASELINE_RUN = "run"
BASELINE_NONE = "none"

JudgeResults = Callable[[Sequence[CaseResult], SpendCap], Awaitable[Grounding]]


@dataclass(frozen=True)
class AgenticReport:
    evaluator_version: str
    dataset_version: str
    dataset_approval: str
    source_snapshot: str
    generated_at: str
    dry_run: bool
    baseline_source: str
    agentic: Report
    advanced: Report | None
    metrics: AgenticMetrics
    gates: list[GateResult]
    spent_usd: float
    max_usd: float
    stopped_by_cap: bool


def load_baseline(path: Path, golden: GoldenSet, *, dry_run: bool) -> list[CaseResult]:
    """Advanced results from an earlier Agentic report, so a repeat run does not pay for them."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    advanced = payload.get("advanced")
    if not advanced:
        raise ValueError(f"{path} holds no advanced baseline")
    measured_on = (payload.get("dataset_version"), payload.get("source_snapshot"))
    if measured_on != (golden.dataset_version, golden.source_snapshot):
        raise ValueError(f"{path} was measured on another dataset or snapshot")
    if payload.get("dry_run") and not dry_run:
        raise ValueError(f"{path} is a dry run; its baseline is synthetic")
    return [
        CaseResult(
            case["case_id"],
            case["category"],
            Status(case["status"]),
            correct=bool(case["correct"]),
        )
        for case in advanced["cases"]
    ]


def _reserve(cases: Sequence[GoldenCase]) -> float:
    """What the dearest case could cost, kept free so the cap is never passed by a case."""
    return max(case_worst_usd(case, AGENTIC_TURN_COST_CEILING_USD) for case in cases)


def _stopper(cap: SpendCap, reserve_usd: float) -> Callable[[CaseResult], bool]:
    """Charges each finished case; stops when the next one could pass the cap."""

    def should_stop(result: CaseResult) -> bool:
        if result.status is not Status.SKIPPED:
            cap.charge(result.cost_usd, reserve_usd)
        return not cap.allows(reserve_usd)

    return should_stop


async def run_agentic(
    *,
    golden: GoldenSet,
    cases: Sequence[GoldenCase],
    agentic_target: EvalTarget,
    advanced_target: EvalTarget | None,
    baseline_results: Sequence[CaseResult] | None,
    cap: SpendCap,
    judge: JudgeResults | None,
    dry_run: bool,
) -> AgenticReport:
    agentic = await run_golden_set(
        agentic_target, golden, cases, should_stop=_stopper(cap, _reserve(cases))
    )
    ran = [case for case in cases if case.id in {r.case_id for r in agentic.cases}]
    advanced = None
    if advanced_target is not None and ran:
        advanced = await _run_baseline(advanced_target, golden, ran, cap)
    baseline = advanced.cases if advanced is not None else baseline_results or []
    grounding = await judge(agentic.cases, cap) if judge is not None else None
    metrics = compute_metrics({case.id: case for case in cases}, agentic.cases, baseline, grounding)
    return AgenticReport(
        evaluator_version=EVALUATOR_VERSION,
        dataset_version=golden.dataset_version,
        dataset_approval=golden.approval.status,
        source_snapshot=golden.source_snapshot,
        generated_at=datetime.now(UTC).isoformat(timespec="seconds"),
        dry_run=dry_run,
        baseline_source=_baseline_source(advanced, baseline_results),
        agentic=agentic,
        advanced=advanced,
        metrics=metrics,
        gates=[*agentic.gates, *evaluate_agentic_gates(metrics)],
        # Fake targets price their turns to exercise the metrics; none of it is real money.
        spent_usd=0.0 if dry_run else cap.spent_usd,
        max_usd=cap.max_usd,
        stopped_by_cap=len(ran) < len(cases) or _cut_short(advanced_target, advanced, ran),
    )


async def _run_baseline(
    target: EvalTarget, golden: GoldenSet, cases: Sequence[GoldenCase], cap: SpendCap
) -> Report | None:
    reserve = _reserve(cases)
    # The runner asks to stop only after a case, so the first one is checked here.
    if not cap.allows(reserve):
        return None
    return await run_golden_set(target, golden, cases, should_stop=_stopper(cap, reserve))


def _cut_short(
    target: EvalTarget | None, report: Report | None, cases: Sequence[GoldenCase]
) -> bool:
    return target is not None and len(report.cases if report else ()) < len(cases)


def _baseline_source(advanced: Report | None, loaded: Sequence[CaseResult] | None) -> str:
    if advanced is not None:
        return BASELINE_RUN
    return "report" if loaded else BASELINE_NONE
