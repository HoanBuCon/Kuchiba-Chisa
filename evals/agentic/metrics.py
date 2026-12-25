"""Agentic exit-gate metrics computed from case results (QUAL-007, COST-002, AGT-008)."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from evals.dataset import Behavior, GoldenCase, WebExpectation
from evals.gates import AGENTIC_TURN_COST_CEILING_USD, QUAL_007_CATEGORIES
from evals.metrics import percentile, wilson_interval
from evals.scoring import CaseResult, Status
from evals.web_usage import WEB_TOOLS

# Mirrors app.domain.interfaces.agent_runtime; a test keeps these equal to the runtime's names.
PLANNER_STEP = "plan"
STATUS_RUNNING = "running"


def _scored(results: Sequence[CaseResult]) -> list[CaseResult]:
    return [result for result in results if result.status is Status.SCORED]


def _rate(part: int, whole: int) -> float | None:
    return part / whole if whole else None


def tools_called(result: CaseResult) -> tuple[str, ...]:
    """One name per tool start, in order; the planner's own steps are not tools."""
    steps = result.steps or ()
    return tuple(
        tool for tool, status in steps if status == STATUS_RUNNING and tool != PLANNER_STEP
    )


@dataclass(frozen=True)
class Qual007:
    n_paired: int
    agentic_accuracy: float | None
    advanced_accuracy: float | None
    gain: float | None
    agentic_ci95: tuple[float, float]


def qual_007(agentic: Sequence[CaseResult], advanced: Sequence[CaseResult]) -> Qual007:
    """Accuracy gain on the cases both modes scored, in the three QUAL-007 categories."""
    baseline = {r.case_id: r for r in _scored(advanced) if r.category in QUAL_007_CATEGORIES}
    paired = [r for r in _scored(agentic) if r.case_id in baseline]
    agentic_right = sum(r.correct for r in paired)
    advanced_right = sum(baseline[r.case_id].correct for r in paired)
    agentic_accuracy = _rate(agentic_right, len(paired))
    advanced_accuracy = _rate(advanced_right, len(paired))
    gain = None
    if agentic_accuracy is not None and advanced_accuracy is not None:
        gain = agentic_accuracy - advanced_accuracy
    return Qual007(
        len(paired),
        agentic_accuracy,
        advanced_accuracy,
        gain,
        wilson_interval(agentic_right, len(paired)),
    )


@dataclass(frozen=True)
class CostStats:
    n_measured: int
    n_unmeasured: int
    mean_usd: float | None
    p50_usd: float | None
    p95_usd: float | None
    max_usd: float | None
    share_over_ceiling: float | None
    over_ceiling: tuple[str, ...]


def cost_stats(
    results: Sequence[CaseResult], ceiling: float = AGENTIC_TURN_COST_CEILING_USD
) -> CostStats:
    """Per case; the Agentic set keeps every case to one turn, so a case is a turn (COST-002)."""
    scored = _scored(results)
    costs = {r.case_id: r.cost_usd for r in scored if r.cost_usd is not None}
    values = list(costs.values())
    over = tuple(case_id for case_id, cost in costs.items() if cost > ceiling)
    return CostStats(
        n_measured=len(values),
        n_unmeasured=len(scored) - len(values),
        mean_usd=sum(values) / len(values) if values else None,
        p50_usd=percentile(values, 0.50),
        p95_usd=percentile(values, 0.95),
        max_usd=max(values) if values else None,
        share_over_ceiling=_rate(len(over), len(values)),
        over_ceiling=over,
    )


@dataclass(frozen=True)
class AskUserStats:
    n_expected: int
    asked_when_expected: float | None
    n_answerable: int
    asked_when_answerable: float | None


def ask_user_stats(results: Sequence[CaseResult], cases: Mapping[str, GoldenCase]) -> AskUserStats:
    """AGT-008: the loop asks when the question is ambiguous and does not ask when it is not."""
    scored = [r for r in _scored(results) if r.case_id in cases]
    expected = [r for r in scored if cases[r.case_id].expected_behavior is Behavior.ASK_USER]
    answerable = [r for r in scored if cases[r.case_id].expected_behavior is Behavior.ANSWER]
    return AskUserStats(
        n_expected=len(expected),
        asked_when_expected=_rate(sum(bool(r.interrupted) for r in expected), len(expected)),
        n_answerable=len(answerable),
        asked_when_answerable=_rate(sum(bool(r.interrupted) for r in answerable), len(answerable)),
    )


@dataclass(frozen=True)
class ToolStats:
    calls_by_tool: dict[str, int]
    mean_tool_calls: float | None
    n_web_forbidden: int
    web_misuse_rate: float | None
    web_misuse: tuple[str, ...]


def tool_stats(results: Sequence[CaseResult], cases: Mapping[str, GoldenCase]) -> ToolStats:
    """Misuse is any web lookup on a case that must stay on the corpus (ADR-0009)."""
    scored = [r for r in _scored(results) if r.steps is not None]
    calls = Counter(tool for r in scored for tool in tools_called(r))
    forbidden = [r for r in scored if cases[r.case_id].web is WebExpectation.NONE]
    misuse = tuple(r.case_id for r in forbidden if WEB_TOOLS & set(tools_called(r)))
    return ToolStats(
        calls_by_tool=dict(sorted(calls.items())),
        mean_tool_calls=_rate(sum(calls.values()), len(scored)),
        n_web_forbidden=len(forbidden),
        web_misuse_rate=_rate(len(misuse), len(forbidden)),
        web_misuse=misuse,
    )


@dataclass(frozen=True)
class Grounding:
    judged_cases: int
    groundedness: float | None
    citation_precision: float | None
    serious_statements: int
    # Answers that had corpus sources to judge, judged or not.
    judgeable_cases: int


@dataclass(frozen=True)
class Coverage:
    """How many selected cases each gate has to see before it may pass."""

    cases: int
    qual_007: int
    ask_user: int
    web_forbidden: int


def coverage_of(cases: Mapping[str, GoldenCase]) -> Coverage:
    selected = cases.values()
    return Coverage(
        cases=len(cases),
        qual_007=sum(case.category.value in QUAL_007_CATEGORIES for case in selected),
        ask_user=sum(case.expected_behavior is Behavior.ASK_USER for case in selected),
        web_forbidden=sum(case.web is WebExpectation.NONE for case in selected),
    )


@dataclass(frozen=True)
class AgenticMetrics:
    n_cases: int
    n_scored: int
    coverage: Coverage
    qual_007: Qual007
    cost: CostStats
    ask_user: AskUserStats
    tools: ToolStats
    n_latencies: int
    latency_p95_ms: float | None
    grounding: Grounding | None = None
    notes: list[str] = field(default_factory=list)


def compute_metrics(
    cases: Mapping[str, GoldenCase],
    agentic: Sequence[CaseResult],
    advanced: Sequence[CaseResult],
    grounding: Grounding | None = None,
) -> AgenticMetrics:
    latencies = [r.latency_ms for r in _scored(agentic) if r.latency_ms is not None]
    return AgenticMetrics(
        n_cases=len(agentic),
        n_scored=len(_scored(agentic)),
        coverage=coverage_of(cases),
        qual_007=qual_007(agentic, advanced),
        cost=cost_stats(agentic),
        ask_user=ask_user_stats(agentic, cases),
        tools=tool_stats(agentic, cases),
        n_latencies=len(latencies),
        latency_p95_ms=percentile(latencies, 0.95),
        grounding=grounding,
    )
