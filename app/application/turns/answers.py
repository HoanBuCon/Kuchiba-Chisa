"""What happens to a composed answer before it is stored: boundaries, sources and images."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from typing import Any

from app.application.entity_images import EntityImageService
from app.application.turns.events import STATUS_BOUNDARY_REFUSED
from app.domain.models.evidence import Evidence
from app.domain.services.chisa_voice import WEB_SOURCES_LEAD
from app.domain.services.guardrails.safety_boundaries import apply_boundaries
from app.domain.services.knowledge.advanced_retrieval import AdvancedEvidence
from app.domain.services.knowledge.composer import ComposedAnswer, web_citation, web_evidence_id
from app.domain.services.knowledge.web_context import TIER_WEB_OTHER, WebSource

ENTITY_COLLECTION = "kb_entities"


def with_web_sources(
    answer: ComposedAnswer, sources: Sequence[WebSource], *, structured: bool = False
) -> ComposedAnswer:
    """Lists the web sources the answer did not cite, so none is hidden from the user (ADV-013)."""
    if not sources or answer.abstained or answer.status == STATUS_BOUNDARY_REFUSED:
        return answer
    if structured:
        cited = {citation.evidence_id for citation in answer.citations}
        rest = [source for source in sources if web_evidence_id(source) not in cited]
        # Cited sources already hold 1..n by first appearance; the rest continue after them.
        extra = tuple(
            web_citation(source, number)
            for number, source in enumerate(rest, start=len(answer.citations) + 1)
        )
        return replace(answer, citations=(*answer.citations, *extra))
    lines = (f"- {' '.join(source.title.split())}: {source.url}" for source in sources)
    return replace(answer, text="\n\n".join((answer.text, "\n".join((WEB_SOURCES_LEAD, *lines)))))


def agent_web_source(item: Evidence) -> WebSource:
    """The agent's search has no tier policy, so its pages carry the neutral web tier."""
    url = item.provenance.source_id
    return WebSource(item.provenance.source_title or url, url, TIER_WEB_OTHER)


def bounded(message: str, answer: ComposedAnswer) -> ComposedAnswer:
    """A refused reply keeps no sentiment, so it cannot move Chisa's emotions (EMO-002)."""
    check = apply_boundaries(message, answer.text, answer.intimacy)
    if check.replaced:
        return ComposedAnswer(check.text, abstained=False, status=STATUS_BOUNDARY_REFUSED)
    return replace(answer, text=check.text)


class EntityIllustrator:
    def __init__(self, images: EntityImageService | None, citations_v2: bool) -> None:
        self._images = images
        self._citations_v2 = citations_v2

    def with_citation_images(
        self, answer: ComposedAnswer, found: AdvancedEvidence
    ) -> ComposedAnswer:
        """Entity pages get their main image on the citation card; every other source has none."""
        if not self._citations_v2 or self._images is None or not answer.citations:
            return answer
        entities = {
            item.evidence_id: item.provenance.source_id
            for item in found.evidence
            if item.provenance.collection == ENTITY_COLLECTION
        }
        return replace(
            answer,
            citations=tuple(
                replace(citation, image=self._images.for_entity(entities[citation.evidence_id]))
                if citation.evidence_id in entities
                else citation
                for citation in answer.citations
            ),
        )

    def entity_image(
        self, found: AdvancedEvidence, answer: ComposedAnswer
    ) -> dict[str, Any] | None:
        """Only a grounded answer about exactly one entity shows an image (KNW-010)."""
        if self._images is None or answer.abstained or found.abstain or found.listed:
            return None
        titles = {
            item.provenance.source_id
            for item in found.evidence
            if item.provenance.collection == ENTITY_COLLECTION
        }
        return self._images.for_entity(next(iter(titles))) if len(titles) == 1 else None
