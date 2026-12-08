"""One call that picks the lane and writes a standalone English question (ADV-003, ADV-010)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Protocol

from app.domain.interfaces.llm_provider import LLMCallBudget
from app.domain.services.knowledge.cues import (
    asks_current,
    asks_for_theory,
    search_ready,
)
from app.domain.services.knowledge.lane_router import Lane


class UnderstandingError(RuntimeError):
    """The understander could not answer; the turn falls back to the deterministic lane."""


@dataclass(frozen=True)
class PriorTurn:
    question: str
    answer: str


class QuestionType(StrEnum):
    LORE_CANON = "lore_canon"
    # Fan theories and unexplained lore: the community often holds what the wiki cannot (ADV-013).
    LORE_THEORY = "lore_theory"
    META_CURRENT = "meta_current"
    OUT_OF_CORPUS = "out_of_corpus"
    PERSONAL = "personal"


# Only these may be reclassified: a personal or news question that says "theory" is still that.
_THEORY_OVERRIDES = (None, QuestionType.LORE_CANON, QuestionType.OUT_OF_CORPUS)



class WebNeed(StrEnum):
    NONE = "none"
    MAYBE = "maybe"
    REQUIRED = "required"


@dataclass(frozen=True)
class PlanFilters:
    entities: tuple[str, ...] = ()
    entity_type: str | None = None
    chapter: str | None = None


@dataclass(frozen=True)
class Understanding:
    lane: Lane
    # Standalone English question; empty for the companion lane.
    query: str
    # The fields below are filled only under ADV_SUBQUERIES; a field that failed to parse is empty.
    subqueries: tuple[str, ...] = ()
    filters: PlanFilters | None = None
    question_type: QuestionType | None = None
    web_need: WebNeed = WebNeed.NONE
    web_query: str = ""


def with_theory_rule(understood: Understanding, message: str) -> Understanding:
    """Obvious theory wording decides the type by rule, whatever the LLM guessed."""
    if understood.question_type not in _THEORY_OVERRIDES or not asks_for_theory(message):
        return understood
    return replace(understood, question_type=QuestionType.LORE_THEORY)


def with_current_rule(understood: Understanding, message: str) -> Understanding:
    """News wording decides the type by rule, so a slang or accent-free message reaches the web."""
    if understood.question_type not in _THEORY_OVERRIDES or not asks_current(message):
        return understood
    return replace(
        understood,
        question_type=QuestionType.META_CURRENT,
        web_need=WebNeed.REQUIRED,
        web_query=search_ready(understood.web_query or understood.query or message),
    )


class IQuestionUnderstander(Protocol):
    async def understand(
        self,
        message: str,
        previous: Sequence[PriorTurn],
        budget: LLMCallBudget | None = None,
    ) -> Understanding: ...
