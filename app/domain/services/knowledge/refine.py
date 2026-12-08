"""Refine: the one fast-model call of corrective retrieval, fed titles and snippets (ADV-012)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from app.domain.interfaces.llm_provider import LLMCallBudget
from app.domain.models.evidence import Evidence
from app.domain.services.knowledge.understanding import QuestionType

# The call must never see a whole passage: a title and a short head are enough to judge a miss.
SNIPPET_CHARS = 200
MAX_REFINE_HITS = 8


class RefineError(RuntimeError):
    """The refiner could not answer; the turn abstains instead of retrying."""


class RefineAction(StrEnum):
    REWRITE = "rewrite"
    WEB = "web"
    ABSTAIN = "abstain"


@dataclass(frozen=True)
class RefineDecision:
    action: RefineAction
    # The new English query for a rewrite, or the web query for a web decision.
    query: str = ""


@dataclass(frozen=True)
class RefineHit:
    title: str
    snippet: str


@dataclass(frozen=True)
class RefineRequest:
    """The search plan plus what was found; deliberately carries no full evidence text."""

    query: str
    subqueries: tuple[str, ...]
    entities: tuple[str, ...]
    question_type: QuestionType | None
    web_allowed: bool
    hits: tuple[RefineHit, ...]


class IRefiner(Protocol):
    async def refine(
        self, request: RefineRequest, budget: LLMCallBudget | None = None
    ) -> RefineDecision: ...


def refine_hits(evidence: Sequence[Evidence]) -> tuple[RefineHit, ...]:
    return tuple(
        RefineHit(item.provenance.source_title or "", item.text[:SNIPPET_CHARS])
        for item in evidence[:MAX_REFINE_HITS]
    )


def web_allowed(question_type: QuestionType | None) -> bool:
    """Lore canon stays on the wiki (KNW-008); an unknown type is treated as canon."""
    return question_type is not None and question_type is not QuestionType.LORE_CANON
