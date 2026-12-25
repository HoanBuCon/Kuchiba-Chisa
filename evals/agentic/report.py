"""Render the Agentic exit-gate report as JSON (full records) and a short Markdown summary."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from evals.agentic.metrics import tools_called
from evals.agentic.runner import AgenticReport
from evals.report import gate_row
from evals.scoring import CaseResult, Status


def _usd(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.5f}"


def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value * 100:.1f}%"


def _seconds(milliseconds: float | None) -> str:
    return "n/a" if milliseconds is None else f"{milliseconds / 1000:.1f}s"


def _flag(value: bool | None) -> str:
    return "-" if value is None else ("yes" if value else "no")


def _case_row(result: CaseResult) -> str:
    tools = ", ".join(tools_called(result)) or "-"
    correct = result.correct if result.status is Status.SCORED else None
    return (
        f"| {result.case_id} | {result.category} | {result.status.value} | {_flag(correct)} "
        f"| {_flag(result.abstained)} | {_flag(result.interrupted)} | {tools} "
        f"| {_usd(result.cost_usd)} | {_seconds(result.latency_ms)} |"
    )


def render_markdown(report: AgenticReport) -> str:
    metrics, qual = report.metrics, report.metrics.qual_007
    banner = " [DRY RUN, synthetic data]" if report.dry_run else ""
    lines = [
        f"# Agentic exit gate on {report.dataset_version}{banner}",
        "",
        f"Evaluator `{report.evaluator_version}`, dataset approval `{report.dataset_approval}`, "
        f"snapshot `{report.source_snapshot}`, generated {report.generated_at}.",
        f"Spent {report.spent_usd:.5f} of {report.max_usd:.2f} USD"
        f"{', stopped early by the cap' if report.stopped_by_cap else ''}. "
        f"Baseline: {report.baseline_source}.",
        "",
        "## QUAL-007",
        "",
        f"Paired cases {qual.n_paired}: Agentic {_pct(qual.agentic_accuracy)}, "
        f"Advanced {_pct(qual.advanced_accuracy)}, gain {_pct(qual.gain)}.",
        "",
        "## Cost, latency, tools",
        "",
        f"Cost per turn (USD): p50 {_usd(metrics.cost.p50_usd)}, p95 {_usd(metrics.cost.p95_usd)}, "
        f"max {_usd(metrics.cost.max_usd)}; "
        f"over the ceiling {_pct(metrics.cost.share_over_ceiling)}"
        f"; unmeasured {metrics.cost.n_unmeasured}.",
        f"Latency p95: {_seconds(metrics.latency_p95_ms)}.",
        f"ask_user: asked when expected {_pct(metrics.ask_user.asked_when_expected)} "
        f"(n={metrics.ask_user.n_expected}), asked on answerable "
        f"{_pct(metrics.ask_user.asked_when_answerable)} (n={metrics.ask_user.n_answerable}).",
        f"Web misuse on lore: {_pct(metrics.tools.web_misuse_rate)} "
        f"(n={metrics.tools.n_web_forbidden}); calls by tool {metrics.tools.calls_by_tool}.",
        "",
        "## Gates",
        "",
        "| Category | Metric | Bound | Value | Verdict | Scope |",
        "|---|---|---|---|---|---|",
        *[gate_row(gate) for gate in report.gates],
        "",
        "## Cases",
        "",
        "| Case | Category | Status | Correct | Abstained | Asked | Tools | Cost USD | Latency |",
        "|---|---|---|---|---|---|---|---|---|",
        *[_case_row(result) for result in report.agentic.cases],
        "",
    ]
    return "\n".join(lines)


def write_agentic_report(report: AgenticReport, directory: Path, stem: str) -> tuple[Path, Path]:
    directory.mkdir(parents=True, exist_ok=True)
    json_path, markdown_path = directory / f"{stem}.json", directory / f"{stem}.md"
    json_path.write_text(json.dumps(asdict(report), ensure_ascii=False, indent=2), encoding="utf-8")
    markdown_path.write_text(render_markdown(report), encoding="utf-8")
    return json_path, markdown_path
