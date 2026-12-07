"""One call that picks the lane and writes a standalone English question (ADV-003, ADV-010)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from app.domain.interfaces.llm_provider import LLMCallBudget
from app.domain.services.knowledge.lane_router import Lane


class UnderstandingError(RuntimeError):
    """The understander could not answer; the turn falls back to the deterministic lane."""


@dataclass(frozen=True)
class PriorTurn:
    question: str
    answer: str


class QuestionType(StrEnum):
    LORE_CANON = "lore_canon"
    META_CURRENT = "meta_current"
    OUT_OF_CORPUS = "out_of_corpus"
    PERSONAL = "personal"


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


class IQuestionUnderstander(Protocol):
    async def understand(
        self,
        message: str,
        previous: Sequence[PriorTurn],
        budget: LLMCallBudget | None = None,
    ) -> Understanding: ...
