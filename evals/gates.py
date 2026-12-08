"""Per-category gates for web and citation behaviour of golden v2.7 (ADR-0009, GRD-006)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from evals.scoring import Summary

# SRS 6.5: a group below the minimum sample is reported but never blocks a release.
MIN_BLOCKING_SAMPLE = 50
CITATION_VALIDITY_FLOOR = 1.0
WEB_EXPECTATION_FLOOR = 0.90
CANON_CONTROL_NO_WEB_FLOOR = 0.95
HEDGE_FLOOR = 1.0
CANON_CONTROL_ACCURACY_FLOOR = 0.90
STRUCTURED_ACCURACY_FLOOR = 0.80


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
        ("hedge_rate", HEDGE_FLOOR),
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
