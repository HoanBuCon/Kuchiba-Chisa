"""Advanced retrieval as a fixed flow: lookups, search, one correction pass (ADV-001, ADV-007)."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass

from app.domain.interfaces.llm_provider import LLMCallBudget
from app.domain.interfaces.observability import IOperationalTelemetry, NoopOperationalTelemetry
from app.domain.models.evidence import Evidence
from app.domain.observability.steps import StepKind, register_step
from app.domain.services.knowledge.corrective import (
    DIALOGUE_LIMIT,
    CorrectiveRetrieval,
    FirstRound,
)
from app.domain.services.knowledge.cues import asks_acquisition
from app.domain.services.knowledge.evidence_merge import merge_results, unique_evidence
from app.domain.services.knowledge.lane_router import CHISA
from app.domain.services.knowledge.lore_search import (
    ILoreIndex,
    LoreSearchResult,
    LoreSearchService,
    to_evidence,
)
from app.domain.services.knowledge.question_router import QuestionRoute, QuestionRouter
from app.domain.services.knowledge.refine import IRefiner
from app.domain.services.knowledge.structured_tools import StructuredTools
from app.domain.services.knowledge.understanding import Understanding

# The single-query path's evidence size, so planning more searches never grows the prompt.
MAX_MERGED_EVIDENCE = 6
# The standalone question plus at most two extra sub-queries (ADV-003 caps the plan at three).
MAX_SEARCHES = 3
LORE_SEARCH_STEP = register_step("lore_search", StepKind.RETRIEVE)
STRUCTURED_LOOKUP_STEP = register_step("structured_lookup", StepKind.RETRIEVE)
SUBQUERY_SEARCH_STEP = register_step("subquery_search", StepKind.RETRIEVE)
DIALOGUE_FALLBACK_STEP = register_step("dialogue_fallback", StepKind.RETRIEVE)


@dataclass(frozen=True)
class AdvancedEvidence:
    evidence: tuple[Evidence, ...]
    query: str
    # Nothing strong enough was found, so the Composer must abstain in Chisa's voice.
    abstain: bool
    expanded: bool
    degraded: tuple[str, ...]
    # An exact list from structured data; given to the Composer alone, because the LLM
    # skipped these short lines for longer passages when it saw both.
    listed: tuple[Evidence, ...] = ()
    # The sub-queries actually searched, so the Context Packer can keep one passage for each.
    subqueries: tuple[str, ...] = ()
    # Set when Refine chose the web for a non-canon question; the web slice consumes it.
    web_query: str = ""


class AdvancedRetrieval:
    def __init__(
        self,
        search: LoreSearchService,
        tools: StructuredTools,
        router: QuestionRouter,
        dialogue: ILoreIndex,
        telemetry: IOperationalTelemetry | None = None,
        *,
        subqueries_enabled: bool = False,
        corrective_enabled: bool = False,
        refiner: IRefiner | None = None,
        web_available: bool = False,
    ) -> None:
        self._subqueries_enabled = subqueries_enabled
        self._search = search
        self._tools = tools
        self._router = router
        self._dialogue = dialogue
        self._telemetry = telemetry or NoopOperationalTelemetry()
        self._corrective = (
            CorrectiveRetrieval(
                search,
                tools,
                router,
                dialogue,
                self._telemetry,
                refiner,
                web_available=web_available,
            )
            if corrective_enabled
            else None
        )

    async def retrieve(
        self,
        question: str,
        budget: LLMCallBudget | None = None,
        *,
        english: str | None = None,
        subqueries: Sequence[str] = (),
        plan: Understanding | None = None,
    ) -> AdvancedEvidence:
        searches = self._searches(english, subqueries)
        if len(searches) > 1:
            with self._telemetry.step(SUBQUERY_SEARCH_STEP):
                found = await self._search_subqueries(question, budget, searches)
        else:
            with self._telemetry.step(LORE_SEARCH_STEP):
                found = await self._search.search(question, budget, english=english)
        route = self._router.route((question, found.query), found.entities)
        if route.unknown_chapter:
            # Search would find a similar name, like "Act VII" for an unreleased "Chapter VII".
            return AdvancedEvidence((), found.query, True, False, found.degraded)
        with self._telemetry.step(STRUCTURED_LOOKUP_STEP):
            listed = self._listed(route)
            cards = self._cards(question, found, route)
            decisive = bool(cards) and self._card_decides(question, route)
            profiles = (
                *cards,
                *(item for item in map(self._tools.get_entity, route.profiles) if item is not None),
            )
        if self._corrective is not None:
            first = FirstRound(
                question, found, listed, profiles, searches, named=decisive
            )
            return await self._corrected(first, budget, plan)
        # A profile card is context, not an answer: a question about a fact the card lacks
        # must still abstain, so only listings, strong results and a sole-subject card count.
        sufficient = bool(listed) or found.strong or decisive
        extra: tuple[Evidence, ...] = ()
        expanded = False
        if not sufficient and found.entities:
            with self._telemetry.step(DIALOGUE_FALLBACK_STEP):
                extra = await self._dialogue_evidence(found.query, found.vector, found.entities)
            expanded = True
        evidence = unique_evidence((*listed, *profiles, *found.evidence, *extra))
        return AdvancedEvidence(
            evidence=evidence,
            query=found.query,
            abstain=not sufficient and not extra,
            expanded=expanded,
            degraded=found.degraded,
            listed=listed,
            subqueries=searches if len(searches) > 1 else (),
        )

    async def _corrected(
        self, first: FirstRound, budget: LLMCallBudget | None, plan: Understanding | None
    ) -> AdvancedEvidence:
        assert self._corrective is not None
        done = await self._corrective.correct(first, budget, plan)
        return AdvancedEvidence(
            evidence=done.evidence,
            query=done.query,
            abstain=done.abstain,
            expanded=done.expanded,
            degraded=done.degraded,
            listed=first.listed,
            subqueries=first.searches if len(first.searches) > 1 else (),
            web_query=done.web_query,
        )

    def _cards(
        self, question: str, found: LoreSearchResult, route: QuestionRoute
    ) -> tuple[Evidence, ...]:
        """Cards of named item or location pages, which have no text chunks for search to find.

        A strong search keeps the evidence unchanged, unless the question asks where to get a thing.
        """
        if found.strong and not asks_acquisition(question):
            return ()
        return tuple(item for item in map(self._tools.get_entity, route.named_cards) if item)

    @staticmethod
    def _card_decides(question: str, route: QuestionRoute) -> bool:
        """A card answers alone only as the one subject; beside another entity it is context."""
        return asks_acquisition(question) or all(name == CHISA for name in route.profiles)

    def _searches(self, english: str | None, subqueries: Sequence[str]) -> tuple[str, ...]:
        """The standalone question always runs; sub-queries only add the searches it lacks."""
        if not self._subqueries_enabled or not subqueries:
            return ()
        ordered = dict.fromkeys(q for q in (english, *subqueries) if q)
        return tuple(ordered)[:MAX_SEARCHES]

    async def _search_subqueries(
        self,
        question: str,
        budget: LLMCallBudget | None,
        searches: Sequence[str],
    ) -> LoreSearchResult:
        """One search per English query, merged, so no translation runs."""
        results = await asyncio.gather(
            *(self._search.search(question, budget, english=text) for text in searches)
        )
        return self._merged(results, searches[0])

    def _merged(self, results: Sequence[LoreSearchResult], query: str) -> LoreSearchResult:
        return merge_results(results, query, MAX_MERGED_EVIDENCE, standalone_first=True)

    def _listed(self, route: QuestionRoute) -> tuple[Evidence, ...]:
        quests = (
            self._tools.list_quests(
                location=route.quest_location,
                chapter=route.quest_chapter,
                character=route.quest_character,
            )
            if route.lists_quests
            else ()
        )
        entities = (
            self._tools.find_entities(fields=route.entity_fields, entity_type="resonator")
            if route.entity_fields
            else ()
        )
        return (*quests, *entities)

    async def _dialogue_evidence(
        self, query: str, vector: tuple[float, ...], entities: tuple[str, ...]
    ) -> tuple[Evidence, ...]:
        """Dialogue only when canon falls short, and only about the entity asked (ADV-005)."""
        hits = await self._dialogue.search(
            query, vector, own_titles=(), mentioned=entities, limit=DIALOGUE_LIMIT
        )
        return tuple(to_evidence(hit, hit.score) for hit in hits)
