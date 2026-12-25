"""Pin the exact bytes every eval report writer puts on disk."""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path

import pytest

from evals.agentic.metrics import (
    AgenticMetrics,
    AskUserStats,
    CostStats,
    Coverage,
    Qual007,
    ToolStats,
)
from evals.agentic.report import write_agentic_report
from evals.agentic.runner import AgenticReport
from evals.emotion.compare import compare_sheet
from evals.entity_link.measure import LinkGroup, RetrievalGroup
from evals.entity_link.report import EntityLinkReport
from evals.entity_link.report import write_report as write_entity_link_report
from evals.gates import GateResult
from evals.memory.report import MemoryReport
from evals.memory.report import write_report as write_memory_report
from evals.memory.scoring import GroupStats, MemorySummary, Outcome, ProbeRecord
from evals.report import write_report as write_golden_report
from evals.runner import Report
from evals.scoring import CaseResult, Status, Summary

SNAPSHOTS = Path(__file__).parent / "fixtures" / "reporting"

GATES = [
    GateResult("canon", "accuracy", 0.9, 0.95, 60, True, True),
    GateResult("web", "web_expectation_rate", 0.9, 0.5, 12, False, False),
    GateResult("structured", "accuracy", 0.8, None, 0, None, False),
    GateResult(
        "agentic",
        "latency_p95_ms",
        30000.0,
        12345.678,
        4,
        False,
        True,
        ceiling=True,
        requirement="PERF-006",
        n_expected=5,
    ),
    GateResult(
        "agentic",
        "cost",
        0.01,
        None,
        0,
        False,
        False,
        ceiling=True,
        requirement="COST-002",
        n_expected=3,
    ),
]

CASES = [
    CaseResult(
        "lore-001",
        "multi_hop",
        Status.SCORED,
        correct=True,
        abstained=False,
        latency_ms=2345.0,
        answer="Câu trả lời",
        citations=({"tier": "canon"},),
        steps=(("tool", "search_lore"),),
        interrupted=False,
        cost_usd=0.00123,
        llm_calls=2,
    ),
    CaseResult("lore-002", "enumeration", Status.ERROR, detail="timeout"),
]


def _summary(value: float | None, latency: float | None) -> Summary:
    return Summary(
        n_total=3,
        n_scored=2,
        n_skipped=0,
        n_error=1,
        accuracy=value,
        accuracy_with_errors=value,
        accuracy_ci95=(0.1, 0.9),
        mean_fact_recall=1.0,
        hit_at_5=None,
        mrr_at_10=0.333,
        abstain_precision=value,
        abstain_precision_ci95=(0.0, 1.0),
        false_abstain_rate=0.0,
        multi_hop_abstain_rate=None,
        persona_addressing=value,
        latency_p50_ms=latency,
        latency_p95_ms=latency,
        citation_validity=value,
        web_expectation_rate=None,
        web_attempt_rate=0.125,
        canon_web_calls_per_turn=1.5,
    )


def _golden(manual_review: list[str]) -> Report:
    return Report(
        evaluator_version="evals-1",
        dataset_version="golden-x",
        dataset_approval="approved",
        source_snapshot="snap",
        target="http",
        generated_at="2026-12-25T00:00:00+00:00",
        overall=_summary(0.75, 1234.4),
        by_category={"multi_hop": _summary(None, None)},
        by_split={"dev": _summary(1.0, 0.5)},
        unverified_cases=["lore-002"],
        manual_review=manual_review,
        cases=CASES,
        gates=GATES,
    )


def _agentic(*, flagged: bool) -> AgenticReport:
    value = 0.5 if flagged else None
    metrics = AgenticMetrics(
        n_cases=2,
        n_scored=1,
        coverage=Coverage(2, 2, 0, 0),
        qual_007=Qual007(1, value, value, value, (0.0, 1.0)),
        cost=CostStats(1, 1, value, value, value, value, value, ()),
        ask_user=AskUserStats(0, value, 1, value),
        tools=ToolStats({"search_lore": 1}, value, 0, value, ()),
        n_latencies=1,
        latency_p95_ms=2345.0 if flagged else None,
        notes=["ghi chú"],
    )
    return AgenticReport(
        evaluator_version="evals-agentic-1",
        dataset_version="golden-x",
        dataset_approval="approved",
        source_snapshot="snap",
        generated_at="2026-12-25T00:00:00+00:00",
        dry_run=flagged,
        baseline_source="run",
        agentic=_golden([]),
        advanced=None,
        metrics=metrics,
        gates=GATES,
        spent_usd=0.5,
        max_usd=2.0,
        stopped_by_cap=flagged,
    )


def _memory(*, dry_run: bool) -> MemoryReport:
    stats = GroupStats(5, 3, 1, 1, 0, 2, 0.6, (0.2, 0.9))
    empty = GroupStats(0, 0, 0, 0, 0, 0, None, (0.0, 1.0))
    return MemoryReport(
        dataset_version="mem-x",
        target="http",
        generated_at="2026-12-25T00:00:00+00:00",
        dry_run=dry_run,
        judged=not dry_run,
        summary=MemorySummary(stats, {"recall": stats, "guest": empty}),
        gates=GATES[:3],
        records=[ProbeRecord("mem-a-001", "recall", "p1", "probe", Outcome.PASSED, answer="Dạ")],
        spent_usd_estimate=0.0125,
        halted="budget reached" if dry_run else None,
        unverified_scenarios=["mem-a-001"],
    )


def _entity_link(*, with_retrieval: bool) -> EntityLinkReport:
    group = RetrievalGroup(3, 0.5, 1.0, 0.25, 0.75, 0.1, 0.2, 1, (0.3, 0.9))
    return EntityLinkReport(
        dataset_version="e9-x",
        corpus_version="corpus-x",
        generated_at="2026-12-25T00:00:00+00:00",
        links={
            "variant": LinkGroup(4, 0.25, 1.5, 1, 0.125, 2),
            "empty": LinkGroup(0, None, None, 0, None, 0),
        },
        gates=GATES[:3],
        verdict="KEEP_OFF",
        reasons=["gate failed: x (0.500)"],
        examples=[{"id": "e9-variant-001", "text": "Ai là Trường Ly?", "introduced": ["X"]}],
        retrieval={"variant": group} if with_retrieval else None,
        unverified_queries=2,
        notes=["a note"],
    )


WRITERS: dict[str, Callable[[Path], tuple[Path, Path]]] = {
    "golden": lambda out: write_golden_report(_golden(["lore-001", "lore-002"]), out, "golden"),
    "golden_no_review": lambda out: write_golden_report(_golden([]), out, "golden_no_review"),
    "agentic": lambda out: write_agentic_report(_agentic(flagged=True), out, "agentic"),
    "agentic_empty": lambda out: write_agentic_report(
        _agentic(flagged=False), out, "agentic_empty"
    ),
    "memory": lambda out: write_memory_report(_memory(dry_run=False), out, "memory"),
    "memory_halted": lambda out: write_memory_report(_memory(dry_run=True), out, "memory_halted"),
    "entity_link": lambda out: write_entity_link_report(
        _entity_link(with_retrieval=True), out, "entity_link"
    ),
    "entity_link_no_retrieval": lambda out: write_entity_link_report(
        _entity_link(with_retrieval=False), out, "entity_link_no_retrieval"
    ),
}


def _emotion_sheet(kind: str) -> str:
    before = {"kind": kind, "metrics": {"a": 1, "nested": {"b": 0.25, "meets": True}, "gone": 2}}
    after = {"kind": kind, "metrics": {"a": 0.5, "nested": {"b": 0.75}, "new": 3}}
    return compare_sheet(before, after)


def _on_disk(snapshot: Path) -> bytes:
    """The snapshot as `write_text` would have written it on this platform."""
    return snapshot.read_text(encoding="utf-8").replace("\n", os.linesep).encode()


@pytest.mark.parametrize("name", sorted(WRITERS))
def test_report_files_match_their_snapshots(name: str, tmp_path: Path) -> None:
    written = WRITERS[name](tmp_path / "out")

    assert [path.name for path in written] == [f"{name}.json", f"{name}.md"]
    for path in written:
        assert path.read_bytes() == _on_disk(SNAPSHOTS / path.name), path.name


@pytest.mark.parametrize("kind", ["labels", "scenarios"])
def test_emotion_comparison_matches_its_snapshot(kind: str) -> None:
    snapshot = SNAPSHOTS / f"emotion_compare_{kind}.md"

    assert _emotion_sheet(kind) == snapshot.read_text(encoding="utf-8")
