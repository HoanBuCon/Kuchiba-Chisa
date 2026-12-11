"""Per-category gates for web and citation behaviour of golden v2.7 (ADR-0009, GRD-006)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

from evals.scoring import Summary

# SRS 6.5: a group below the minimum sample is reported but never blocks a release.
MIN_BLOCKING_SAMPLE = 50
CITATION_VALIDITY_FLOOR = 1.0
WEB_EXPECTATION_FLOOR = 0.90
CANON_CONTROL_NO_WEB_FLOOR = 0.95
CANON_CONTROL_ACCURACY_FLOOR = 0.90
STRUCTURED_ACCURACY_FLOOR = 0.80


class MemoryGroup(Protocol):
    """The two numbers a memory gate reads; `evals.memory.scoring.GroupStats` satisfies it."""

    @property
    def n(self) -> int: ...

    @property
    def rate(self) -> float | None: ...


@dataclass(frozen=True)
class GateResult:
    category: str
    metric: str
    floor: float
    value: float | None
    n_scored: int
    passed: bool | None
    blocking: bool


def _gate(category: str, metric: str, floor: float, summary: Summary) -> GateResult:
    value = getattr(summary, metric)
    return GateResult(
        category=category,
        metric=metric,
        floor=floor,
        value=value,
        n_scored=summary.n_scored,
        passed=None if value is None else value >= floor,
        blocking=summary.n_scored >= MIN_BLOCKING_SAMPLE,
    )


# The floors for one category; `overall` carries the citation property for every category.
CATEGORY_GATES: dict[str, tuple[tuple[str, float], ...]] = {
    "lore_theory": (
        ("web_expectation_rate", WEB_EXPECTATION_FLOOR),
        ("citation_validity", CITATION_VALIDITY_FLOOR),
    ),
    "canon_control": (
        ("web_expectation_rate", CANON_CONTROL_NO_WEB_FLOOR),
        ("accuracy", CANON_CONTROL_ACCURACY_FLOOR),
        ("citation_validity", CITATION_VALIDITY_FLOOR),
    ),
    "meta": (("web_expectation_rate", WEB_EXPECTATION_FLOOR),),
    "structured": (("accuracy", STRUCTURED_ACCURACY_FLOOR),),
}


def evaluate_gates(overall: Summary, by_category: Mapping[str, Summary]) -> list[GateResult]:
    gates = [_gate("overall", "citation_validity", CITATION_VALIDITY_FLOOR, overall)]
    for category, floors in CATEGORY_GATES.items():
        if category in by_category:
            summary = by_category[category]
            gates += [_gate(category, metric, floor, summary) for metric, floor in floors]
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
    """No decided probe, no verdict; errors and inconclusive probes already count as misses."""
    gates = []
    for category, metric, floor in MEMORY_GATES:
        group = overall if category == "overall" else by_category.get(category)
        if group is None:
            continue
        gates.append(
            GateResult(
                category=category,
                metric=metric,
                floor=floor,
                value=group.rate,
                n_scored=group.n,
                passed=None if group.rate is None else group.rate >= floor,
                blocking=group.n >= MIN_BLOCKING_SAMPLE,
            )
        )
    return gates


# E9 (KNW-009): Han-Viet aliases may link only if the eval shows they add no confusion.
NO_CONFUSION_FLOOR = 1.0


def _clean_rate(bad: int, total: int, metric: str) -> GateResult:
    value = None if total == 0 else 1 - bad / total
    return GateResult(
        category="entity_link",
        metric=metric,
        floor=NO_CONFUSION_FLOOR,
        value=value,
        n_scored=total,
        passed=None if value is None else value >= NO_CONFUSION_FLOOR,
        blocking=total >= MIN_BLOCKING_SAMPLE,
    )


def evaluate_entity_link_gates(
    controls: int, new_wrong: int, retrieval: tuple[int, int] | None = None
) -> list[GateResult]:
    """`retrieval` is (questions measured, questions whose first right page ranks lower)."""
    gates = [_clean_rate(new_wrong, controls, "KNW-009 questions without a new wrong link")]
    if retrieval is not None:
        gates.append(
            _clean_rate(retrieval[1], retrieval[0], "KNW-009 questions without regression")
        )
    return gates
