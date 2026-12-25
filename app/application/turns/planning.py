"""Which lane answers a message and whether it searches the web (ADV-003, ADV-012)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from app.application.turns.contracts import TurnRequest
from app.domain.ingestion.entity_linking import EntityLinker
from app.domain.interfaces.llm_provider import LLMCallBudget
from app.domain.interfaces.observability import (
    CounterSignal,
    IOperationalTelemetry,
    TelemetryDimensions,
)
from app.domain.models.thread import TurnRecord
from app.domain.services.knowledge.advanced_retrieval import AdvancedEvidence
from app.domain.services.knowledge.cues import (
    asks_acquisition,
    asks_current,
    asks_for_theory,
    search_ready,
    theory_web_query,
)
from app.domain.services.knowledge.lane_router import CHISA, Lane, choose_lane
from app.domain.services.knowledge.turn_budget import narrow_to_companion
from app.domain.services.knowledge.understanding import (
    IQuestionUnderstander,
    PriorTurn,
    QuestionType,
    Understanding,
    UnderstandingError,
    WebNeed,
    with_current_rule,
    with_theory_rule,
)
from app.domain.services.knowledge.web_context import WebReason

UNDERSTANDING_TURNS = 2
DEGRADED_UNDERSTANDING = "understanding_failed"


@dataclass(frozen=True)
class TurnPlan:
    lane: Lane
    english: str | None = None
    degraded: tuple[str, ...] = ()
    subqueries: tuple[str, ...] = ()
    understanding: Understanding | None = None
    # Empty unless the plan allows web; a maybe-need gives way once the corpus answers alone.
    web_query: str = ""
    web_required: bool = False
    # Theory questions search wider, because community posts and wiki pages share the budget.
    web_theory: bool = False
    # A canon question that only might need the web waits for the corpus verdict before searching.
    web_deferred: bool = False


def _web_query(understood: Understanding) -> str:
    """Theory always searches; canon and the rest only on a stated need; personal never."""
    kind = understood.question_type
    if kind is None or kind is QuestionType.PERSONAL:
        return ""
    if kind is not QuestionType.LORE_THEORY and understood.web_need is WebNeed.NONE:
        return ""
    query = understood.web_query or understood.query
    if kind is QuestionType.LORE_THEORY:
        return theory_web_query(query)
    return search_ready(query)


def _defers_web(understood: Understanding) -> bool:
    """A maybe-need on a canon question is decided by the corpus, so no search starts blindly."""
    return (
        understood.question_type is QuestionType.LORE_CANON
        and understood.web_need is WebNeed.MAYBE
    )


def corpus_is_strong(found: AdvancedEvidence) -> bool:
    return bool(found.listed) or (bool(found.evidence) and not found.abstain)


def speculative_reason(plan: TurnPlan) -> WebReason:
    if plan.web_theory:
        return WebReason.THEORY
    return WebReason.REQUIRED if plan.web_required else WebReason.MAYBE


def late_web_query(plan: TurnPlan, found: AdvancedEvidence) -> str:
    """The search to run once retrieval is done: Refine's choice, else a deferred maybe-need."""
    if found.web_query:
        return found.web_query
    if plan.web_deferred and not corpus_is_strong(found):
        return plan.web_query
    return ""


def _asks_world(understood: Understanding, message: str) -> bool:
    """A theory, news or acquisition wording is never small talk, whatever the LLM guessed."""
    return (
        understood.question_type in (QuestionType.LORE_THEORY, QuestionType.META_CURRENT)
        or asks_acquisition(message)
    )


def _only_chisa(entities: Sequence[str]) -> bool:
    return all(entity == CHISA for entity in entities)


class TurnPlanner:
    def __init__(
        self,
        linker: EntityLinker | None,
        understander: IQuestionUnderstander | None,
        telemetry: IOperationalTelemetry,
    ) -> None:
        self._linker = linker
        self._understander = understander
        self._telemetry = telemetry

    async def plan(
        self, request: TurnRequest, history: list[TurnRecord], budget: LLMCallBudget
    ) -> TurnPlan:
        entities = self._linker.link(request.message) if self._linker is not None else ()
        lane = choose_lane(request.message, entities)
        # Rules that are sure of the lane leave nothing for the understander to decide (ADV-003).
        if lane is Lane.COMPANION or self._understander is None:
            if lane is Lane.COMPANION:
                self._count_understanding("skipped_rules")
                narrow_to_companion(budget)
            return self._rule_plan(lane, request.message, entities=entities)
        recent = history[-UNDERSTANDING_TURNS:]
        previous = [PriorTurn(turn.question, turn.answer) for turn in recent]
        try:
            understood = await self._understander.understand(request.message, previous, budget)
        except UnderstandingError:
            # The message itself is the query, so retrieval does not spend a second call.
            return self._rule_plan(
                lane, request.message, (DEGRADED_UNDERSTANDING,), entities
            )
        understood = with_current_rule(
            with_theory_rule(understood, request.message, entities), request.message
        )
        if (
            understood.lane is Lane.COMPANION
            and _only_chisa(entities)
            and not _asks_world(understood, request.message)
        ):
            return TurnPlan(Lane.COMPANION)
        # A lore question sent to companion would be answered from nothing, so it stays grounded.
        if understood.lane is Lane.COMPANION:
            self._count_understanding("overridden")
        return TurnPlan(
            Lane.ADVANCED,
            understood.query or request.message,
            subqueries=understood.subqueries,
            understanding=understood,
            web_query=_web_query(understood),
            # A theory is searched whatever the corpus holds, so a strong corpus never cancels it.
            web_required=understood.web_need is WebNeed.REQUIRED
            or understood.question_type is QuestionType.LORE_THEORY,
            web_theory=understood.question_type is QuestionType.LORE_THEORY,
            web_deferred=_defers_web(understood),
        )

    @staticmethod
    def _rule_plan(
        lane: Lane,
        message: str,
        degraded: tuple[str, ...] = (),
        entities: Sequence[str] = (),
    ) -> TurnPlan:
        """Without an understanding, theory wording alone still sends the message to the web."""
        anchored = any(entity != CHISA for entity in entities)
        theory = lane is Lane.ADVANCED and asks_for_theory(message, has_entity=anchored)
        current = lane is Lane.ADVANCED and not theory and asks_current(message)
        web_query = search_ready(message)
        return TurnPlan(
            lane,
            message if degraded else None,
            degraded,
            web_query=web_query if theory or current else "",
            web_required=theory or current,
            web_theory=theory,
        )

    def _count_understanding(self, outcome: str) -> None:
        self._telemetry.count(
            CounterSignal.QUESTION_UNDERSTANDING, TelemetryDimensions(outcome=outcome)
        )
