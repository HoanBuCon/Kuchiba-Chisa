"""Per-turn LLM call budget of the Advanced lane (ADV-009)."""

from __future__ import annotations

from enum import StrEnum

from app.domain.interfaces.llm_provider import LLMCallBudget
from app.domain.services.knowledge.lane_router import Lane

# The understanding step and the Composer.
BASE_CALLS = 2
# A companion reply is the only call: the rules, not the understander, chose that lane.
COMPANION_CALLS = 1
MAX_RETRIEVAL_ROUNDS = 2


class Extension(StrEnum):
    """What a turn can ask for beyond the base budget; each is granted at most once."""

    REFINE = "refine"
    VISION = "vision"
    WEB = "web"


_EXTRA_CALLS = {Extension.REFINE: 1, Extension.VISION: 1, Extension.WEB: 0}
# A refine call belongs to the Advanced lane only; Agentic has its own ceiling (AGT-006).
_ADVANCED_ONLY = frozenset({Extension.REFINE})


def new_advanced_budget(timeout_seconds: float) -> LLMCallBudget:
    budget = LLMCallBudget.with_deadline(max_calls=BASE_CALLS, timeout_seconds=timeout_seconds)
    budget.lane = Lane.ADVANCED.value
    return budget


def request_extension(budget: LLMCallBudget, extension: Extension) -> bool:
    """Asks for the call an extension needs; False means it must be skipped and the turn degrade."""
    if extension in _ADVANCED_ONLY and budget.lane != Lane.ADVANCED.value:
        return False
    remaining = budget.remaining_seconds()
    if remaining is not None and remaining <= 0:
        return False
    budget.extend(extension.value, _EXTRA_CALLS[extension])
    return True


def narrow_to_companion(budget: LLMCallBudget) -> None:
    budget.lane = Lane.COMPANION.value
    budget.limit_remaining(COMPANION_CALLS)


def begin_retrieval_round(budget: LLMCallBudget) -> bool:
    """Counts a retrieval round; False once the turn has used its two (ADV-009)."""
    if budget.retrieval_rounds >= MAX_RETRIEVAL_ROUNDS:
        return False
    budget.retrieval_rounds += 1
    return True
