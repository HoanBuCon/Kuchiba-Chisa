"""Write a memory-suite run as JSON and a short Markdown summary."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from evals.gates import GateResult
from evals.memory.scoring import GroupStats, MemorySummary, ProbeRecord
from evals.reporting import cell, floor_gate_row, write_report_pair

EVALUATOR_VERSION = "evals-memory-1.0.0"


@dataclass(frozen=True)
class MemoryReport:
    dataset_version: str
    target: str
    generated_at: str
    dry_run: bool
    judged: bool
    summary: MemorySummary
    gates: list[GateResult]
    records: list[ProbeRecord]
    spent_usd_estimate: float
    halted: str | None = None
    unverified_scenarios: list[str] = field(default_factory=list)
    evaluator_version: str = EVALUATOR_VERSION


def _row(name: str, stats: GroupStats) -> str:
    low, high = stats.ci95
    return (
        f"| {name} | {stats.n} | {stats.passed} | {stats.failed} | {stats.inconclusive} "
        f"| {stats.errors} | {stats.skipped} | {cell(stats.rate)} | {low:.2f}-{high:.2f} |"
    )


def render_markdown(report: MemoryReport) -> str:
    mode = "DRY RUN, scores are meaningless" if report.dry_run else "live"
    judge = "judge on" if report.judged else "deterministic checks only"
    lines = [
        f"# Memory eval: {report.target} on {report.dataset_version} ({mode}, {judge})",
        "",
        f"Evaluator `{report.evaluator_version}`, generated {report.generated_at}, "
        f"estimated spend {report.spent_usd_estimate:.3f} USD.",
        "",
        "| Group | Decided | Passed | Failed | Inconclusive | Errors | Skipped | Rate | 95% CI |",
        "|---|---|---|---|---|---|---|---|---|",
        _row("**overall**", report.summary.overall),
        *[_row(name, stats) for name, stats in report.summary.by_category.items()],
        "",
        "## Gates",
        "",
        "| Metric | Floor | Value | Verdict | Scope |",
        "|---|---|---|---|---|",
        *[floor_gate_row(gate, cell(gate.value)) for gate in report.gates],
        "",
        f"Unverified scenarios: {len(report.unverified_scenarios)}.",
    ]
    if report.halted:
        lines += ["", f"Run halted early: {report.halted}"]
    return "\n".join(lines) + "\n"


def write_report(report: MemoryReport, directory: Path, stem: str) -> tuple[Path, Path]:
    return write_report_pair(report, render_markdown(report), directory, stem)
