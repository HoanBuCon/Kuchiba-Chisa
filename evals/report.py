"""Render an evaluation report as JSON and a short Markdown summary."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from evals.gates import GateResult
from evals.runner import Report
from evals.scoring import Summary

_METRICS = (
    ("accuracy", "Accuracy"),
    ("accuracy_with_errors", "Accuracy incl. errors"),
    ("mean_fact_recall", "Fact recall"),
    ("hit_at_5", "Hit@5"),
    ("mrr_at_10", "MRR@10"),
    ("abstain_precision", "Abstain precision"),
    ("false_abstain_rate", "False abstain"),
    ("multi_hop_abstain_rate", "Multi-hop abstain"),
    ("persona_addressing", "Persona addressing"),
    ("latency_p95_ms", "Latency p95 (ms)"),
    ("citation_validity", "Citation validity"),
    ("web_expectation_rate", "Web as expected"),
    ("web_attempt_rate", "Web attempted"),
    ("canon_web_calls_per_turn", "Canon web calls/turn"),
)


def _cell(value: float | None) -> str:
    if value is None:
        return "n/a"
    return f"{value:.0f}" if value > 1 else f"{value:.2f}"


def _row(name: str, summary: Summary) -> str:
    low, high = summary.accuracy_ci95
    precision_low, precision_high = summary.abstain_precision_ci95
    cells = [name, f"{summary.n_scored}/{summary.n_total}"]
    cells += [_cell(getattr(summary, key)) for key, _ in _METRICS]
    cells.append(f"{low:.2f}–{high:.2f}")
    cells.append(f"{precision_low:.2f}–{precision_high:.2f}")
    return "| " + " | ".join(cells) + " |"


def _gate_number(gate: GateResult, value: float | None) -> str:
    """Requirement gates mix dollars, milliseconds and ratios, so they print the exact number."""
    if gate.requirement and value is not None:
        return f"{value:.4g}"
    return _cell(value)


def gate_row(gate: GateResult) -> str:
    verdict = {None: "n/a", True: "pass", False: "FAIL"}[gate.passed]
    sample = f"{gate.n_scored}/{gate.n_expected}" if gate.requirement else f"{gate.n_scored}"
    scope = "blocking" if gate.blocking else f"report only (n={sample})"
    bound = "≤" if gate.ceiling else "≥"
    name = f"{gate.metric} ({gate.requirement})" if gate.requirement else gate.metric
    return (
        f"| {gate.category} | {name} | {bound} {_gate_number(gate, gate.floor)} "
        f"| {_gate_number(gate, gate.value)} | {verdict} | {scope} |"
    )


def render_markdown(report: Report) -> str:
    interval_labels = ["Accuracy 95% CI", "Abstain precision 95% CI"]
    header = ["Category", "Scored"] + [label for _, label in _METRICS] + interval_labels
    lines = [
        f"# Eval report: {report.target} on {report.dataset_version}",
        "",
        f"Evaluator `{report.evaluator_version}`, dataset approval `{report.dataset_approval}`, "
        f"snapshot `{report.source_snapshot}`, generated {report.generated_at}.",
        "",
        "| " + " | ".join(header) + " |",
        "|" + "---|" * len(header),
        _row("**overall**", report.overall),
        *[_row(name, summary) for name, summary in report.by_category.items()],
        *[_row(f"*split: {name}*", summary) for name, summary in report.by_split.items()],
        "",
        "## Gates",
        "",
        "| Category | Metric | Floor | Value | Verdict | Scope |",
        "|---|---|---|---|---|---|",
        *[gate_row(gate) for gate in report.gates],
        "",
        f"Manual review sample: {', '.join(report.manual_review) or 'none'}.",
        f"Unverified ground truth: {len(report.unverified_cases)} cases.",
        "",
    ]
    return "\n".join(lines)


def write_report(report: Report, directory: Path, stem: str) -> tuple[Path, Path]:
    directory.mkdir(parents=True, exist_ok=True)
    json_path, markdown_path = directory / f"{stem}.json", directory / f"{stem}.md"
    json_path.write_text(json.dumps(asdict(report), ensure_ascii=False, indent=2), encoding="utf-8")
    markdown_path.write_text(render_markdown(report), encoding="utf-8")
    return json_path, markdown_path
