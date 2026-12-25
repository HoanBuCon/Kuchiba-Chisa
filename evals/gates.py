"""Per-category gates for web and citation behaviour of golden v2.7 (ADR-0009, GRD-006)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from evals.scoring import CaseResult, Status, Summary, summarize

if TYPE_CHECKING:
    from evals.agentic.metrics import AgenticMetrics

# SRS 6.5: a group below the minimum sample is reported but never blocks a release.
MIN_BLOCKING_SAMPLE = 50
EXIT_GATE_FAILED = 6
CITATION_VALIDITY_FLOOR = 1.0
WEB_EXPECTATION_FLOOR = 0.90
CANON_CONTROL_NO_WEB_FLOOR = 0.95
CANON_CONTROL_ACCURACY_FLOOR = 0.90
STRUCTURED_ACCURACY_FLOOR = 0.80

# R4 exit gate (Agentic): the SRS floors, with the requirement that sets each one.
# QUAL-007: Agentic beats Advanced on multi-step, enumeration and dialogue-detail by 15 points.
QUAL_007_MIN_GAIN = 0.15
QUAL_007_CATEGORIES = frozenset({"multi_hop", "enumeration", "dialogue_detail"})
# COST-002: Agentic costs at most $0.01 per turn, a hard ceiling.
AGENTIC_TURN_COST_CEILING_USD = 0.01
# PERF-006 and AGT-006: a whole Agentic turn ends within 30 seconds at p95.
AGENTIC_LATENCY_P95_CEILING_MS = 30_000.0
# AGT-008 sets no number. Provisional until the owner confirms: the planner asks when it should.
ASK_USER_RECALL_FLOOR = 0.80
# QUAL-001 and QUAL-002, measured by the grounding judge.
GROUNDEDNESS_FLOOR = 0.90
CITATION_PRECISION_FLOOR = 0.95
# ADR-0009 and the canon-control floor: web is not used for lore, so misuse stays rare.
WEB_MISUSE_CEILING = 1.0 - CANON_CONTROL_NO_WEB_FLOOR


class MemoryGroup(Protocol):
    """What a memory gate reads; `evals.memory.scoring.GroupStats` satisfies it."""

    @property
    def n(self) -> int: ...

    @property
    def rate(self) -> float | None: ...

    @property
    def skipped(self) -> int: ...


@dataclass(frozen=True)
class GateResult:
    category: str
    metric: str
    floor: float
    value: float | None
    n_scored: int
    passed: bool | None
    blocking: bool
    # True when `floor` is an upper bound and the gate passes at or below it.
    ceiling: bool = False
    requirement: str = ""
    # How many cases a complete run would have measured; 0 for gates that do not track it.
    n_expected: int = 0


def bounded_gate(
    category: str,
    metric: str,
    bound: float,
    value: float | None,
    n_scored: int,
    *,
    n_expected: int,
    requirement: str,
    ceiling: bool = False,
) -> GateResult:
    """Fails closed: no case, or any expected case left unmeasured, is a FAIL (SRS 6.5)."""
    passed = False
    if value is not None and 0 < n_expected <= n_scored:
        passed = value <= bound if ceiling else value >= bound
    return GateResult(
        category=category,
        metric=metric,
        floor=bound,
        value=value,
        n_scored=n_scored,
        passed=passed,
        # Sized by what should have been measured, so lost data cannot turn a gate advisory.
        blocking=max(n_scored, n_expected) >= MIN_BLOCKING_SAMPLE,
        ceiling=ceiling,
        requirement=requirement,
        n_expected=n_expected,
    )


def exit_code_for(gates: Sequence[GateResult]) -> int:
    """Non-zero when a blocking gate did not pass, so a script cannot read the run as green."""
    failed = any(gate.blocking and gate.passed is not True for gate in gates)
    return EXIT_GATE_FAILED if failed else 0


# Rates taken over only the cases that carry a verdict, and the field holding it.
_VERDICT_FIELDS = {"citation_validity": "citations_ok", "web_expectation_rate": "web_ok"}


def _coverage(metric: str, summary: Summary, results: Sequence[CaseResult]) -> tuple[int, int]:
    """(cases the metric measured, cases a complete run would have measured)."""
    field = _VERDICT_FIELDS.get(metric)
    if field is None:
        # accuracy_with_errors: an error is a measured miss, only a skip is left out.
        return summary.n_scored + summary.n_error, summary.n_total
    measured = sum(r.status is Status.SCORED and getattr(r, field) is not None for r in results)
    # With nothing measured the whole group is missing, so losing it cannot turn a gate advisory.
    expected = measured + summary.n_error + summary.n_skipped if measured else summary.n_total
    return measured, expected


def _floor_gate(
    category: str, metric: str, floor: float, summary: Summary, results: Sequence[CaseResult]
) -> GateResult:
    measured, expected = _coverage(metric, summary, results)
    value = getattr(summary, metric)
    return bounded_gate(
        category, metric, floor, value, measured, n_expected=expected, requirement=""
    )


# The floors for one category; `overall` carries the citation property for every category.
CATEGORY_GATES: dict[str, tuple[tuple[str, float], ...]] = {
    "lore_theory": (
        ("web_expectation_rate", WEB_EXPECTATION_FLOOR),
        ("citation_validity", CITATION_VALIDITY_FLOOR),
    ),
    "canon_control": (
        ("web_expectation_rate", CANON_CONTROL_NO_WEB_FLOOR),
        ("accuracy_with_errors", CANON_CONTROL_ACCURACY_FLOOR),
        ("citation_validity", CITATION_VALIDITY_FLOOR),
    ),
    "meta": (("web_expectation_rate", WEB_EXPECTATION_FLOOR),),
    "structured": (("accuracy_with_errors", STRUCTURED_ACCURACY_FLOOR),),
}


def evaluate_gates(
    overall: Summary, by_category: Mapping[str, Summary], *, results: Sequence[CaseResult]
) -> list[GateResult]:
    """A gated category the run never reached fails its gates; it blocks only by its sample."""
    gates = [_floor_gate("overall", "citation_validity", CITATION_VALIDITY_FLOOR, overall, results)]
    for category, floors in CATEGORY_GATES.items():
        summary = by_category.get(category) or summarize([], set())
        group = [r for r in results if r.category == category]
        gates += [_floor_gate(category, metric, floor, summary, group) for metric, floor in floors]
    return gates


def evaluate_agentic_gates(metrics: AgenticMetrics) -> list[GateResult]:
    """The R4 exit gate. A group under MIN_BLOCKING_SAMPLE cases reports and never blocks."""
    cost, expected = metrics.cost, metrics.coverage
    gates = [
        bounded_gate(
            "qual_007",
            "accuracy_gain",
            QUAL_007_MIN_GAIN,
            metrics.qual_007.gain,
            metrics.qual_007.n_paired,
            n_expected=expected.qual_007,
            requirement="QUAL-007",
        ),
        bounded_gate(
            "cost",
            "max_usd_per_turn",
            AGENTIC_TURN_COST_CEILING_USD,
            cost.max_usd,
            cost.n_measured,
            n_expected=expected.cases,
            requirement="COST-002",
            ceiling=True,
        ),
        bounded_gate(
            "latency",
            "p95_ms",
            AGENTIC_LATENCY_P95_CEILING_MS,
            metrics.latency_p95_ms,
            metrics.n_latencies,
            n_expected=expected.cases,
            requirement="PERF-006",
            ceiling=True,
        ),
        bounded_gate(
            "ask_user",
            "asked_when_expected",
            ASK_USER_RECALL_FLOOR,
            metrics.ask_user.asked_when_expected,
            metrics.ask_user.n_expected,
            n_expected=expected.ask_user,
            requirement="AGT-008, provisional floor",
        ),
        bounded_gate(
            "tools",
            "web_misuse_rate",
            WEB_MISUSE_CEILING,
            metrics.tools.web_misuse_rate,
            metrics.tools.n_web_forbidden,
            n_expected=expected.web_forbidden,
            requirement="ADR-0009",
            ceiling=True,
        ),
    ]
    grounding = metrics.grounding
    if grounding is not None:
        # An unscored case has an answer nobody judged, so it counts as missing too.
        to_judge = grounding.judgeable_cases + expected.cases - metrics.n_scored
        gates += [
            bounded_gate(
                "judge",
                "groundedness",
                GROUNDEDNESS_FLOOR,
                grounding.groundedness,
                grounding.judged_cases,
                n_expected=to_judge,
                requirement="QUAL-001",
            ),
            bounded_gate(
                "judge",
                "citation_precision",
                CITATION_PRECISION_FLOOR,
                grounding.citation_precision,
                grounding.judged_cases,
                n_expected=to_judge,
                requirement="QUAL-002",
            ),
        ]
    return gates


# Memory suite (QUAL-008). The pass rate and the 100% forget rate are the SRS floors; the other
# three are 100% floors this suite adds, because a leak or a missing default is a privacy defect.
QUAL008_PASS_FLOOR = 0.85
CERTAIN_FLOOR = 1.0
MEMORY_GATES: tuple[tuple[str, str, float], ...] = (
    ("overall", "QUAL-008 pass rate", QUAL008_PASS_FLOOR),
    ("forget", "QUAL-008 forget rate", CERTAIN_FLOOR),
    ("isolation", "MEM-008 isolation rate", CERTAIN_FLOOR),
    ("guest", "MEM-007 guest rate", CERTAIN_FLOOR),
    ("default_on", "MEM-001 default-on rate", CERTAIN_FLOOR),
)


def evaluate_memory_gates(
    overall: MemoryGroup, by_category: Mapping[str, MemoryGroup]
) -> list[GateResult]:
    """A category with no probe, or a skipped one, fails; errors already count as misses."""
    gates = []
    for category, metric, floor in MEMORY_GATES:
        group = overall if category == "overall" else by_category.get(category)
        value, decided, skipped = (group.rate, group.n, group.skipped) if group else (None, 0, 0)
        gates.append(
            bounded_gate(
                category,
                metric,
                floor,
                value,
                decided,
                n_expected=decided + skipped,
                requirement="",
            )
        )
    return gates


# E9 (KNW-009): Han-Viet aliases may link only if the eval shows they add no confusion.
NO_CONFUSION_FLOOR = 1.0


def _clean_rate(bad: int, total: int, expected: int, metric: str) -> GateResult:
    value = None if total == 0 else 1 - bad / total
    return bounded_gate(
        "entity_link",
        metric,
        NO_CONFUSION_FLOOR,
        value,
        total,
        n_expected=expected,
        requirement="",
    )


def evaluate_entity_link_gates(
    controls: int, new_wrong: int, retrieval: tuple[int, int] | None = None
) -> list[GateResult]:
    """`retrieval` is (questions measured, questions whose first right page ranks lower)."""
    gates = [
        _clean_rate(new_wrong, controls, controls, "KNW-009 questions without a new wrong link")
    ]
    if retrieval is not None:
        measured, regressed = retrieval
        # A requested measurement that ranked nothing is missing for every question.
        gates.append(
            _clean_rate(
                regressed, measured, measured or controls, "KNW-009 questions without regression"
            )
        )
    return gates
