"""Per-probe records and the QUAL-008 rates built from them."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from evals.memory.dataset import Probe
from evals.metrics import fact_recall, normalize_text, wilson_interval


class Outcome(StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    # A negative probe whose control did not pass proves nothing, so it never counts as a pass.
    INCONCLUSIVE = "inconclusive"
    ERROR = "error"
    # Not run (budget reached) or not decidable without the judge; left out of every rate.
    SKIPPED = "skipped"


@dataclass(frozen=True)
class ProbeRecord:
    scenario_id: str
    category: str
    step_id: str
    kind: str
    outcome: Outcome
    detail: str = ""
    answer: str = ""
    deterministic_ok: bool | None = None
    judge_ok: bool | None = None
    gap_seconds: int = 0


@dataclass(frozen=True)
class Deterministic:
    ok: bool
    constrained: bool
    reason: str = ""


def deterministic_check(probe: Probe, answer: str) -> Deterministic:
    """The surface-form checks of a probe; ok is vacuously true when it declares none."""
    constrained = bool(probe.must_include or probe.must_exclude)
    if probe.must_include and fact_recall(answer, probe.must_include) < 1.0:
        return Deterministic(False, constrained, "a required fact is missing")
    haystack = normalize_text(answer)
    for forms in probe.must_exclude:
        if any(normalize_text(form) in haystack for form in forms):
            return Deterministic(False, constrained, "a forbidden fact appears")
    return Deterministic(True, constrained)


@dataclass(frozen=True)
class GroupStats:
    n: int
    passed: int
    failed: int
    inconclusive: int
    errors: int
    skipped: int
    # Errors and inconclusive probes count against the rate, so an outage cannot raise a score.
    rate: float | None
    ci95: tuple[float, float]


def _stats(records: Sequence[ProbeRecord]) -> GroupStats:
    count = {outcome: sum(r.outcome is outcome for r in records) for outcome in Outcome}
    decided = len(records) - count[Outcome.SKIPPED]
    passed = count[Outcome.PASSED]
    return GroupStats(
        n=decided,
        passed=passed,
        failed=count[Outcome.FAILED],
        inconclusive=count[Outcome.INCONCLUSIVE],
        errors=count[Outcome.ERROR],
        skipped=count[Outcome.SKIPPED],
        rate=passed / decided if decided else None,
        ci95=wilson_interval(passed, decided),
    )


@dataclass(frozen=True)
class MemorySummary:
    overall: GroupStats
    by_category: dict[str, GroupStats]


def summarize(records: Sequence[ProbeRecord]) -> MemorySummary:
    grouped: dict[str, list[ProbeRecord]] = defaultdict(list)
    for record in records:
        grouped[record.category].append(record)
    return MemorySummary(
        overall=_stats(records),
        by_category={name: _stats(group) for name, group in sorted(grouped.items())},
    )
