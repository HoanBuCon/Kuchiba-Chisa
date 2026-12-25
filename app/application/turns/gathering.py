"""Retrieves lore beside the web search of an Advanced turn (ADV-011, ADV-013)."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

from app.application.turn_steps import CORRECTIVE, RETRIEVE, WEB, AdvancedSteps
from app.application.turns.contracts import IEvidenceFlow, TurnEvent, TurnRequest
from app.application.turns.events import advanced_step
from app.application.turns.planning import (
    TurnPlan,
    corpus_is_strong,
    late_web_query,
    speculative_reason,
)
from app.domain.interfaces.llm_provider import LLMCallBudget
from app.domain.interfaces.observability import IOperationalTelemetry
from app.domain.observability.steps import StepKind, register_step
from app.domain.services.knowledge.advanced_retrieval import AdvancedEvidence
from app.domain.services.knowledge.turn_budget import Extension, request_extension
from app.domain.services.knowledge.web_context import WebContext, WebFindings, WebReason

RETRIEVE_STEP = register_step("retrieve", StepKind.RETRIEVE)
WEB_SEARCH_STEP = register_step("web_search", StepKind.RETRIEVE)


@dataclass(frozen=True)
class Gathered:
    found: AdvancedEvidence
    web: WebFindings


def _web_outcome(steps: AdvancedSteps, web: WebFindings) -> dict[str, Any]:
    """A search that left no source, cancelled or empty, reads as skipped rather than done."""
    if web.sources:
        return steps.done(WEB, count=len(web.sources))
    return steps.skipped(WEB)


class EvidenceGatherer:
    def __init__(
        self,
        flow: IEvidenceFlow,
        web: WebContext | None,
        corrective: bool,
        telemetry: IOperationalTelemetry,
    ) -> None:
        self._flow = flow
        self._web = web
        self._corrective = corrective
        self._telemetry = telemetry

    async def gather(
        self,
        request: TurnRequest,
        plan: TurnPlan,
        budget: LLMCallBudget,
        steps: AdvancedSteps,
    ) -> AsyncIterator[TurnEvent | Gathered]:
        """Retrieves lore beside the speculative web search, announcing each step as it goes."""
        web_task = self._start_web(request, plan)
        try:
            yield advanced_step(steps.started(RETRIEVE))
            if web_task is not None:
                yield advanced_step(steps.started(WEB))
            found = await self._retrieve(request, plan, budget)
            yield advanced_step(steps.done(RETRIEVE, count=len(found.evidence)))
            if found.expanded:
                yield advanced_step(steps.done(CORRECTIVE))
            late_query = late_web_query(plan, found)
            late_web = web_task is None and self._web is not None and bool(late_query)
            if late_web:
                yield advanced_step(steps.started(WEB))
            web = await self._join_web(web_task, request, plan, late_query, found, budget)
            if web_task is not None or late_web:
                yield advanced_step(_web_outcome(steps, web))
            yield Gathered(found, web)
        finally:
            if web_task is not None and not web_task.done():
                web_task.cancel()

    async def _retrieve(
        self, request: TurnRequest, plan: TurnPlan, budget: LLMCallBudget
    ) -> AdvancedEvidence:
        with self._telemetry.step(RETRIEVE_STEP):
            # The plan goes along only under the flag, so a flag-off call is unchanged.
            extra = {"plan": plan.understanding} if self._corrective else {}
            return await self._flow.retrieve(
                request.message,
                budget,
                english=plan.english,
                subqueries=plan.subqueries,
                **extra,
            )

    def _start_web(self, request: TurnRequest, plan: TurnPlan) -> asyncio.Task[WebFindings] | None:
        if self._web is None or not plan.web_query or plan.web_deferred:
            return None
        search = self._search_web(
            self._web,
            request,
            plan.web_query,
            speculative_reason(plan),
            wide=plan.web_theory,
            patient=plan.web_required,
        )
        return asyncio.create_task(search)

    async def _search_web(
        self,
        web: WebContext,
        request: TurnRequest,
        query: str,
        reason: WebReason,
        *,
        wide: bool = False,
        patient: bool = False,
    ) -> WebFindings:
        with self._telemetry.step(WEB_SEARCH_STEP) as span:
            findings = await web.find(
                query,
                wide=wide,
                patient=patient,
                reason=reason,
            )
            span.set_web_search(len(findings.sources), findings.timed_out)
            if findings.degraded:
                span.set_status("degraded")
            return findings

    async def _join_web(
        self,
        task: asyncio.Task[WebFindings] | None,
        request: TurnRequest,
        plan: TurnPlan,
        late_query: str,
        found: AdvancedEvidence,
        budget: LLMCallBudget,
    ) -> WebFindings:
        if task is None:
            # Refine (ADV-012) or a deferred maybe-need sends the question to the web late.
            if self._web is None or not late_query:
                return WebFindings()
            reason = WebReason.REFINE if found.web_query else WebReason.DEFERRED
            findings = await self._search_web(
                self._web, request, late_query, reason, wide=plan.web_theory
            )
        elif not plan.web_required and corpus_is_strong(found):
            task.cancel()
            return WebFindings()
        else:
            findings = await task
        if findings.texts:
            request_extension(budget, Extension.WEB)
        return findings
