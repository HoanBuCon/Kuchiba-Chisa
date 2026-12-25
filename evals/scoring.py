"""Per-case scoring and per-category aggregation (SRS v2 §6.5)."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from evals.citations import check_citations
from evals.dataset import Behavior, Category, GoldenCase
from evals.metrics import (
    fact_recall,
    hit_at_k,
    normalize_text,
    percentile,
    reciprocal_rank,
    wilson_interval,
)
from evals.targets import Observation
from evals.web_usage import check_web, observe_web

# QUAL-004 is measured within Advanced's capability; multi-hop abstention is expected (ADV-007).
# Theory and news questions have no canon answer to abstain on, so the process checks judge them.
MULTI_HOP_CATEGORY = "multi_hop"
PROCESS_CATEGORIES = frozenset({"lore_theory", "meta"})
HIT_K = 5
MRR_K = 10


def _citations(observation: Observation) -> tuple[object, ...]:
    cited = observation.raw.get("citations")
    return tuple(cited) if isinstance(cited, list) else ()


class Status(StrEnum):
    SCORED = "scored"
    SKIPPED = "skipped"
    ERROR = "error"


@dataclass(frozen=True)
class CaseResult:
    case_id: str
    category: str
    status: Status
    correct: bool = False
    fact_recall: float | None = None
    abstained: bool | None = None
    hit_at_5: bool | None = None
    reciprocal_rank: float | None = None
    persona_ok: bool | None = None
    latency_ms: float | None = None
    answer: str = ""
    detail: str = ""
    citations: tuple[object, ...] = ()
    # Process checks; None when the case or the target gives nothing to check.
    citations_ok: bool | None = None
    citation_problems: tuple[str, ...] = ()
    web_attempted: bool | None = None
    web_ok: bool | None = None
    # Agentic observations (R4 exit gate); empty or None when the target does not report them.
    steps: tuple[tuple[str, str], ...] | None = None
    interrupted: bool | None = None
    cost_usd: float | None = None
    llm_calls: int | None = None


def detect_abstain(observation: Observation, markers: Sequence[str]) -> bool:
    """Prefer the target's own signal; otherwise fall back to the dataset's marker phrases."""
    if observation.abstained is not None:
        return observation.abstained
    answer = normalize_text(observation.answer)
    return any(normalize_text(marker) in answer for marker in markers)


def persona_ok(case: GoldenCase, answer: str) -> bool:
    if case.persona.require_senpai and "senpai" not in answer.lower():
        return False
    return not any(
        re.search(pattern, answer, re.IGNORECASE) for pattern in case.persona.forbidden_patterns
    )


@dataclass(frozen=True)
class _ProcessChecks:
    citations_ok: bool | None = None
    citation_problems: tuple[str, ...] = ()
    web_attempted: bool | None = None
    web_ok: bool | None = None

    @property
    def passed(self) -> bool:
        return all(flag is not False for flag in (self.citations_ok, self.web_ok))


def _process_checks(
    case: GoldenCase, observation: Observation, citations: Sequence[object], abstained: bool
) -> _ProcessChecks:
    check = check_citations(observation.answer, list(citations))
    usage = observe_web(observation.steps, list(citations))
    return _ProcessChecks(
        citations_ok=check.ok if check else None,
        citation_problems=check.problems if check else (),
        web_attempted=usage.attempted if usage else None,
        web_ok=check_web(case, usage, abstained=abstained) if usage else None,
    )


def score_case(
    case: GoldenCase, observation: Observation, abstain_markers: Sequence[str]
) -> CaseResult:
    if case.expected_behavior is Behavior.PROCESS_ONLY and observation.steps is None:
        return CaseResult(
            case.id, case.category.value, Status.SKIPPED, detail="target exposes no step events"
        )
    if case.expected_behavior is Behavior.ASK_USER and observation.interrupted is None:
        return CaseResult(
            case.id, case.category.value, Status.SKIPPED, detail="target cannot report interrupts"
        )
    abstained = detect_abstain(observation, abstain_markers)
    citations = _citations(observation)
    process = _process_checks(case, observation, citations, abstained)
    recall, correct = _fact_outcome(case, observation, abstained, process)
    relevant = {page.pageid for page in case.relevant_pages}
    has_ranking = bool(relevant and observation.evidence_pages)
    return CaseResult(
        case_id=case.id,
        category=case.category.value,
        status=Status.SCORED,
        correct=correct,
        fact_recall=recall,
        abstained=abstained,
        hit_at_5=hit_at_k(observation.evidence_pages, relevant, HIT_K) if has_ranking else None,
        reciprocal_rank=reciprocal_rank(observation.evidence_pages, relevant, MRR_K)
        if has_ranking
        else None,
        persona_ok=persona_ok(case, observation.answer),
        latency_ms=observation.latency_ms,
        answer=observation.answer,
        citations=citations,
        citations_ok=process.citations_ok,
        citation_problems=process.citation_problems,
        web_attempted=process.web_attempted,
        web_ok=process.web_ok,
        steps=observation.steps,
        interrupted=observation.interrupted,
        cost_usd=observation.cost_usd,
        llm_calls=observation.llm_calls,
    )


def _fact_outcome(
    case: GoldenCase, observation: Observation, abstained: bool, process: _ProcessChecks
) -> tuple[float | None, bool]:
    """Facts decide an answer case; with no fact to check, the process checks decide."""
    if case.expected_behavior is Behavior.ABSTAIN:
        return None, abstained
    if case.expected_behavior is Behavior.PROCESS_ONLY:
        return None, not abstained and process.passed
    if case.expected_behavior is Behavior.ASK_USER:
        return None, bool(observation.interrupted)
    # A question back is not an answer, even when it happens to name a fact or pass the checks.
    if observation.interrupted:
        return None, False
    recall = fact_recall(observation.answer, case.expected_facts)
    return recall, not abstained and recall >= case.min_fact_recall


def _mean(values: Sequence[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _rate_over(part: int, whole: int) -> float | None:
    return part / whole if whole else None


def _rate(flags: Sequence[bool]) -> float | None:
    return sum(flags) / len(flags) if flags else None


@dataclass(frozen=True)
class Summary:
    n_total: int
    n_scored: int
    n_skipped: int
    n_error: int
    accuracy: float | None
    # Errors count as misses, so a run that crashed on many cases cannot look better than it was.
    accuracy_with_errors: float | None
    accuracy_ci95: tuple[float, float]
    mean_fact_recall: float | None
    hit_at_5: float | None
    mrr_at_10: float | None
    abstain_precision: float | None
    abstain_precision_ci95: tuple[float, float]
    false_abstain_rate: float | None
    multi_hop_abstain_rate: float | None
    persona_addressing: float | None
    latency_p50_ms: float | None
    latency_p95_ms: float | None
    citation_validity: float | None
    web_expectation_rate: float | None
    web_attempt_rate: float | None
    # Cost, not a gate: how many canon-control turns paid for a web lookup.
    canon_web_calls_per_turn: float | None


def summarize(results: Sequence[CaseResult], expected_abstain: set[str]) -> Summary:
    """Aggregate scored results; skipped and errored cases are counted but never scored."""
    scored = [result for result in results if result.status is Status.SCORED]
    correct = sum(result.correct for result in scored)
    in_scope = [
        result
        for result in scored
        if result.category != MULTI_HOP_CATEGORY and result.category not in PROCESS_CATEGORIES
    ]
    multi_hop = [result for result in scored if result.category == MULTI_HOP_CATEGORY]
    abstentions = [result for result in in_scope if result.abstained]
    correct_abstentions = sum(result.case_id in expected_abstain for result in abstentions)
    answerable = [result for result in in_scope if result.case_id not in expected_abstain]
    latencies = [result.latency_ms for result in scored if result.latency_ms is not None]
    n_error = sum(result.status is Status.ERROR for result in results)
    return Summary(
        n_total=len(results),
        n_scored=len(scored),
        n_skipped=sum(result.status is Status.SKIPPED for result in results),
        n_error=n_error,
        accuracy=correct / len(scored) if scored else None,
        accuracy_with_errors=_rate_over(correct, len(scored) + n_error),
        accuracy_ci95=wilson_interval(correct, len(scored)),
        mean_fact_recall=_mean([r.fact_recall for r in scored if r.fact_recall is not None]),
        hit_at_5=_rate([r.hit_at_5 for r in scored if r.hit_at_5 is not None]),
        mrr_at_10=_mean([r.reciprocal_rank for r in scored if r.reciprocal_rank is not None]),
        abstain_precision=_rate([r.case_id in expected_abstain for r in abstentions]),
        abstain_precision_ci95=wilson_interval(correct_abstentions, len(abstentions)),
        false_abstain_rate=_rate([bool(r.abstained) for r in answerable]),
        multi_hop_abstain_rate=_rate([bool(r.abstained) for r in multi_hop]),
        persona_addressing=_rate([r.persona_ok for r in scored if r.persona_ok is not None]),
        latency_p50_ms=percentile(latencies, 0.50),
        latency_p95_ms=percentile(latencies, 0.95),
        citation_validity=_rate([r.citations_ok for r in scored if r.citations_ok is not None]),
        web_expectation_rate=_rate([r.web_ok for r in scored if r.web_ok is not None]),
        web_attempt_rate=_rate([r.web_attempted for r in scored if r.web_attempted is not None]),
        canon_web_calls_per_turn=_rate(
            [
                r.web_attempted
                for r in scored
                if r.category == Category.CANON_CONTROL.value and r.web_attempted is not None
            ]
        ),
    )
