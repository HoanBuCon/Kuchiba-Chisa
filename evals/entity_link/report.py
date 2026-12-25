"""E9 report: the flag-on versus flag-off table, the confusion examples and the KNW-009 verdict."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from evals.entity_link.measure import LinkGroup, RetrievalGroup
from evals.gates import GateResult
from evals.reporting import cell, floor_gate_row, write_report_pair

EVALUATOR_VERSION = "evals-entity-link-1.0.0"
APPROVE = "APPROVE_ON"
KEEP_OFF = "KEEP_OFF"


@dataclass(frozen=True)
class EntityLinkReport:
    dataset_version: str
    corpus_version: str
    generated_at: str
    links: dict[str, LinkGroup]
    gates: list[GateResult]
    verdict: str
    reasons: list[str]
    examples: list[dict[str, object]]
    retrieval: dict[str, RetrievalGroup] | None = None
    unverified_queries: int = 0
    evaluator_version: str = EVALUATOR_VERSION
    notes: list[str] = field(default_factory=list)


def _objection(gate: GateResult) -> str | None:
    """Why this gate cannot support approval; an advisory sample never reads as a pass."""
    if not gate.passed:
        return f"gate failed: {gate.metric} ({cell(gate.value, '.3f')})"
    if not gate.blocking:
        return f"gate sample too small to approve: {gate.metric} (n={gate.n_scored})"
    return None


def verdict_for(gates: list[GateResult], variant_gain: float | None) -> tuple[str, list[str]]:
    """Approve the flag only with no new confusion and a real gain on the names people write."""
    reasons = [reason for reason in map(_objection, gates) if reason]
    if variant_gain is None or variant_gain <= 0:
        reasons.append("the flag adds no link hits on Han-Viet questions")
    return (KEEP_OFF if reasons else APPROVE), reasons


def _pct(value: float | None) -> str:
    return cell(value, ".3f")


def _link_rows(links: dict[str, LinkGroup]) -> list[str]:
    return [
        f"| {kind} | {g.n} | {_pct(g.hit_off)} | {_pct(g.hit_on)} | {g.changed} | {g.new_wrong} "
        f"| {_pct(g.new_wrong_rate)} |"
        for kind, g in links.items()
    ]


def _retrieval_rows(groups: dict[str, RetrievalGroup]) -> list[str]:
    return [
        f"| {kind} | {g.n} | {g.hit_off:.3f} | {g.hit_on:.3f} | {g.recall_off:.3f} "
        f"| {g.recall_on:.3f} | {g.mrr_off:.3f} | {g.mrr_on:.3f} | {g.regressed} |"
        for kind, g in groups.items()
    ]


def render_markdown(report: EntityLinkReport) -> str:
    lines = [
        f"# E9 entity linking with and without Han-Viet ({report.corpus_version})",
        "",
        f"Dataset `{report.dataset_version}`, evaluator `{report.evaluator_version}`, "
        f"{report.generated_at}. Verdict: **{report.verdict}**.",
        "",
        *[f"- {reason}" for reason in report.reasons],
        "",
        "## Entity linking (identical questions, flag off vs on)",
        "",
        "| Kind | Questions | Link hit off | Link hit on | Links changed | New wrong link | Rate |",
        "|---|---|---|---|---|---|---|",
        *_link_rows(report.links),
    ]
    if report.retrieval:
        lines += [
            "",
            "## Retrieval (Hit@5, Recall@5, MRR@10)",
            "",
            "| Kind | Questions | Hit off | Hit on | Recall off | Recall on "
            "| MRR off | MRR on | Regressed |",
            "|---|---|---|---|---|---|---|---|---|",
            *_retrieval_rows(report.retrieval),
        ]
    lines += [
        "",
        "## Gates",
        "",
        "| Metric | Floor | Value | Verdict | Scope |",
        "|---|---|---|---|---|",
        *[floor_gate_row(g, _pct(g.value)) for g in report.gates],
        "",
        "## New wrong links (first examples)",
        "",
        *[f"- {e['id']}: {e['text']} -> {e['introduced']}" for e in report.examples],
        "",
        f"Unverified queries: {report.unverified_queries}.",
        *[f"- {note}" for note in report.notes],
    ]
    return "\n".join(lines) + "\n"


def write_report(report: EntityLinkReport, directory: Path, stem: str) -> tuple[Path, Path]:
    return write_report_pair(report, render_markdown(report), directory, stem)
