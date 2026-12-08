"""Two-tier corrective retrieval: widen deterministically, then one Refine call (ADV-007)."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from app.domain.interfaces.llm_provider import LLMCallBudget
from app.domain.interfaces.observability import (
    CounterSignal,
    IOperationalTelemetry,
    TelemetryDimensions,
)
from app.domain.models.evidence import Evidence
from app.domain.observability.steps import StepKind, register_step
from app.domain.services.knowledge.evidence_merge import merge_results, unique_evidence
from app.domain.services.knowledge.lane_router import Lane
from app.domain.services.knowledge.lore_search import (
    ILoreIndex,
    LoreSearchResult,
    LoreSearchService,
    to_evidence,
)
from app.domain.services.knowledge.question_router import QuestionRouter
from app.domain.services.knowledge.refine import (
    IRefiner,
    RefineAction,
    RefineDecision,
    RefineError,
    RefineRequest,
    refine_hits,
    web_allowed,
)
from app.domain.services.knowledge.structured_tools import StructuredTools
from app.domain.services.knowledge.turn_budget import Extension, request_extension
from app.domain.services.knowledge.understanding import Understanding

DIALOGUE_LIMIT = 8
MAX_WIDENED_EVIDENCE = 6
# Refine plus the Composer: the call after Refine must still fit in the Advanced budget (ADV-009).
CALLS_NEEDED_TO_REFINE = 2
REFINE_EXTRA_CALLS = 1
CORRECTIVE_STEP = register_step("corrective", StepKind.RETRIEVE)
REFINE_STEP = register_step("refine", StepKind.PLAN)


class CorrectiveOutcome(StrEnum):
    SUFFICIENT = "sufficient"
    PARTIAL = "partial"
    REFINED = "refined"
    ABSTAIN = "abstain"


@dataclass(frozen=True)
class FirstRound:
    """What the first retrieval round found, before any correction."""

    question: str
    found: LoreSearchResult
    listed: tuple[Evidence, ...]
    profiles: tuple[Evidence, ...]
    searches: tuple[str, ...]
    # A page with no text chunks was named, so its card answers without a search hit.
    named: bool = False


@dataclass(frozen=True)
class Corrected:
    evidence: tuple[Evidence, ...]
    query: str
    abstain: bool
    expanded: bool
    degraded: tuple[str, ...]
    outcome: CorrectiveOutcome
    # A web decision from Refine, for the web slice to act on; empty when none was made.
    web_query: str = ""


@dataclass(frozen=True)
class _Widened:
    """The single deterministic pass: relaxed search, entity pages and scoped dialogue."""

    search: LoreSearchResult
    pages: tuple[Evidence, ...]
    dialogue: tuple[Evidence, ...]

    @property
    def evidence(self) -> tuple[Evidence, ...]:
        # A weak relaxed search is noise, so only a strong one adds its passages.
        found = self.search.evidence if self.search.strong else ()
        return unique_evidence((*self.pages, *found, *self.dialogue))


def missing_entities(entities: Sequence[str], evidence: Sequence[Evidence]) -> tuple[str, ...]:
    """Entities no passage mentions by title or text."""
    haystacks = [
        f"{item.provenance.source_title or ''}\n{item.text}".casefold() for item in evidence
    ]
    return tuple(
        name for name in entities if not any(name.casefold() in text for text in haystacks)
    )


class CorrectiveRetrieval:
    def __init__(
        self,
        search: LoreSearchService,
        tools: StructuredTools,
        router: QuestionRouter,
        dialogue: ILoreIndex,
        telemetry: IOperationalTelemetry,
        refiner: IRefiner | None = None,
        *,
        web_available: bool = False,
    ) -> None:
        self._web_available = web_available
        self._search = search
        self._tools = tools
        self._router = router
        self._dialogue = dialogue
        self._telemetry = telemetry
        self._refiner = refiner

    async def correct(
        self, first: FirstRound, budget: LLMCallBudget | None, plan: Understanding | None
    ) -> Corrected:
        found = first.found
        sufficient = bool(first.listed) or found.strong or first.named
        gaps = missing_entities(found.entities, (*first.listed, *found.evidence))
        if sufficient and not gaps:
            return self._finish(first, (), CorrectiveOutcome.SUFFICIENT, expanded=False)
        with self._telemetry.step(CORRECTIVE_STEP):
            widened = await self._widen(first, budget, plan)
        if sufficient or widened.search.strong or widened.dialogue:
            return self._finish(first, widened.evidence, CorrectiveOutcome.PARTIAL)
        return await self._refine(first, widened, budget, plan)

    async def _widen(
        self, first: FirstRound, budget: LLMCallBudget | None, plan: Understanding | None
    ) -> _Widened:
        names = tuple(dict.fromkeys((*first.found.entities, *_plan_entities(plan))))
        # A relaxed search would be a second round, leaving none for after Refine (ADV-009).
        relaxed_search = (
            _no_search(first) if self._can_refine(budget) else self._relaxed_search(first, budget)
        )
        dialogue_search = self._scoped_dialogue(first, names)
        relaxed, dialogue = await asyncio.gather(relaxed_search, dialogue_search)
        pages = tuple(item for item in map(self._tools.get_entity, names) if item is not None)
        return _Widened(relaxed, pages, dialogue)

    async def _relaxed_search(
        self, first: FirstRound, budget: LLMCallBudget | None
    ) -> LoreSearchResult:
        queries = first.searches or (first.found.query,)
        results = await asyncio.gather(
            *(
                self._search.search(first.question, budget, english=text, relaxed=True)
                for text in queries
            )
        )
        return merge_results(results, queries[0], MAX_WIDENED_EVIDENCE)

    async def _scoped_dialogue(
        self, first: FirstRound, names: tuple[str, ...]
    ) -> tuple[Evidence, ...]:
        """Dialogue only about the entities and quests asked (ADV-005, E6)."""
        quests = self._router.quest_titles((first.question, first.found.query))
        mentioned = (*names, *quests)
        if not mentioned:
            return ()
        hits = await self._dialogue.search(
            first.found.query,
            first.found.vector,
            own_titles=(),
            mentioned=mentioned,
            limit=DIALOGUE_LIMIT,
        )
        return tuple(to_evidence(hit, hit.score) for hit in hits)

    async def _refine(
        self,
        first: FirstRound,
        widened: _Widened,
        budget: LLMCallBudget | None,
        plan: Understanding | None,
    ) -> Corrected:
        if not self._can_refine(budget):
            reason = () if self._refiner is None else ("refine_skipped_budget",)
            return self._abstained(first, widened.evidence, *reason)
        assert budget is not None
        request_extension(budget, Extension.REFINE)
        current = unique_evidence((*first.found.evidence, *widened.evidence))
        with self._telemetry.step(REFINE_STEP):
            decision = await self._decide(first, current, budget, plan)
        if decision is None:
            return self._abstained(first, widened.evidence, "refine_failed")
        if decision.action is RefineAction.WEB:
            return self._web(first, widened.evidence, decision, plan)
        if decision.action is RefineAction.REWRITE and decision.query:
            return await self._retrieve_again(first, widened.evidence, decision.query, budget)
        return self._abstained(first, widened.evidence)

    def _can_refine(self, budget: LLMCallBudget | None) -> bool:
        """Refine only on a counted Advanced budget, never from an Agentic tool (AGT-006)."""
        return self._refiner is not None and budget is not None and _refine_fits(budget)

    async def _decide(
        self,
        first: FirstRound,
        current: tuple[Evidence, ...],
        budget: LLMCallBudget | None,
        plan: Understanding | None,
    ) -> RefineDecision | None:
        assert self._refiner is not None
        request = RefineRequest(
            query=first.found.query,
            subqueries=first.searches[1:],
            entities=first.found.entities,
            question_type=plan.question_type if plan else None,
            web_allowed=self._web_available and web_allowed(plan.question_type if plan else None),
            hits=refine_hits(current),
        )
        try:
            return await self._refiner.refine(request, budget)
        except RefineError:
            return None

    def _web(
        self,
        first: FirstRound,
        widened: tuple[Evidence, ...],
        decision: RefineDecision,
        plan: Understanding | None,
    ) -> Corrected:
        if not web_allowed(plan.question_type if plan else None):
            return self._abstained(first, widened, "refine_web_blocked")
        query = decision.query or (plan.web_query if plan else "")
        return self._abstained(first, widened, web_query=query)

    async def _retrieve_again(
        self,
        first: FirstRound,
        widened: tuple[Evidence, ...],
        rewrite: str,
        budget: LLMCallBudget | None,
    ) -> Corrected:
        """The one retrieval round after Refine; still weak means abstain."""
        again = await self._search.search(first.question, budget, english=rewrite)
        if not again.strong:
            return self._abstained(first, (*widened, *again.evidence), *again.degraded)
        return self._finish(
            first, (*widened, *again.evidence), CorrectiveOutcome.REFINED, degraded=again.degraded
        )

    def _abstained(
        self,
        first: FirstRound,
        extra: Sequence[Evidence],
        *degraded: str,
        web_query: str = "",
    ) -> Corrected:
        return self._finish(
            first,
            extra,
            CorrectiveOutcome.ABSTAIN,
            degraded=degraded,
            web_query=web_query,
        )

    def _finish(
        self,
        first: FirstRound,
        extra: Sequence[Evidence],
        outcome: CorrectiveOutcome,
        *,
        expanded: bool = True,
        degraded: Sequence[str] = (),
        web_query: str = "",
    ) -> Corrected:
        self._telemetry.count(
            CounterSignal.ADVANCED_CORRECTIVE_RUNS, TelemetryDimensions(outcome=outcome.value)
        )
        evidence = unique_evidence((*first.listed, *first.profiles, *first.found.evidence, *extra))
        return Corrected(
            evidence=evidence,
            query=first.found.query,
            abstain=outcome is CorrectiveOutcome.ABSTAIN,
            expanded=expanded,
            degraded=tuple(dict.fromkeys((*first.found.degraded, *degraded))),
            outcome=outcome,
            web_query=web_query,
        )


def _plan_entities(plan: Understanding | None) -> tuple[str, ...]:
    return plan.filters.entities if plan and plan.filters else ()


def _refine_fits(budget: LLMCallBudget) -> bool:
    """Refine needs its own granted call plus one left for the Composer, checked before granting."""
    if budget.lane != Lane.ADVANCED.value:
        return False
    seconds = budget.remaining_seconds()
    if seconds is not None and seconds <= 0:
        return False
    return budget.remaining_calls + REFINE_EXTRA_CALLS >= CALLS_NEEDED_TO_REFINE


async def _no_search(first: FirstRound) -> LoreSearchResult:
    return LoreSearchResult((), first.found.query, (), (), False, first.found.vector)
