"""Web-usage checks read from the turn's step events and citation tiers (ADV-013, ADR-0009)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from evals.citations import cited_tiers
from evals.dataset import WEB_TIERS, GoldenCase, WebExpectation
from evals.metrics import normalize_text

# Advanced names the step "web"; Agentic names its tool "web_search".
WEB_TOOLS = frozenset({"web", "web_search"})
STATUS_DONE = "done"
# The server writes no theory opener, so the model's own wording must label the speculation.
HEDGE_MARKERS = (
    "giả thuyết",
    "chưa phải tư liệu gốc",
    "không phải tư liệu gốc",
    "người chơi đoán",
    "theory",
    "speculation",
    "not canon",
)
_WEB_TIER_VALUES = frozenset(tier.value for tier in WEB_TIERS)


@dataclass(frozen=True)
class WebUsage:
    attempted: bool
    returned: bool
    tiers: tuple[str, ...]

    @property
    def web_tiers(self) -> tuple[str, ...]:
        return tuple(tier for tier in self.tiers if tier in _WEB_TIER_VALUES)


def observe_web(steps: Sequence[tuple[str, str]] | None, citations: object) -> WebUsage | None:
    """None when the target exposes no step events, so nothing can be said about web use."""
    if steps is None:
        return None
    web_statuses = [status for tool, status in steps if tool in WEB_TOOLS]
    return WebUsage(
        attempted=bool(web_statuses),
        returned=STATUS_DONE in web_statuses,
        tiers=cited_tiers(citations),
    )


def check_web(case: GoldenCase, usage: WebUsage, *, abstained: bool) -> bool | None:
    """True when the turn met the case's web expectation; None when the case sets none."""
    if not _has_web_expectation(case):
        return None
    if case.web is WebExpectation.NONE and (usage.attempted or usage.web_tiers):
        return False
    if case.web is WebExpectation.REQUIRED and not usage.attempted:
        return False
    if abstained:
        return True
    if case.require_tiers and not set(usage.tiers) & {tier.value for tier in case.require_tiers}:
        return False
    return not set(usage.tiers) & {tier.value for tier in case.forbid_tiers}


def _has_web_expectation(case: GoldenCase) -> bool:
    return case.web is not WebExpectation.ANY or bool(case.require_tiers) or bool(case.forbid_tiers)


def is_hedged(answer: str) -> bool:
    text = normalize_text(answer)
    return any(normalize_text(marker) in text for marker in HEDGE_MARKERS)
