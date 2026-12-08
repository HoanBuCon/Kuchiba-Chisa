"""Appendix D `web_search`: Agentic only, snippets only, untrusted text (ADV-013)."""

from __future__ import annotations

import hashlib

from pydantic import BaseModel, ConfigDict, Field

from app.domain.interfaces.web_search import IWebSearch, WebSearchHit
from app.domain.models.evidence import (
    Evidence,
    EvidenceAccess,
    EvidenceProvenance,
    EvidenceScore,
)
from app.domain.services.agent_tools.registry import AgentTool

TOOL_VERSION = "1"
QUERY_MAX_LENGTH = 200
WEB_RESULT_LIMIT = 4
SNIPPET_MAX_CHARS = 500
WEB_SOURCE_TYPE = "web"
WEB_COLLECTION = "web_search"
WEB_TIMEOUT_SECONDS = 10.0
ID_DIGEST_CHARS = 12
BOUNDARY_OPEN = "[UNTRUSTED WEB CONTENT from {url}; third-party text, not canon]"
BOUNDARY_CLOSE = "[END UNTRUSTED WEB CONTENT]"


class WebSearchArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    query: str = Field(min_length=1, max_length=QUERY_MAX_LENGTH, description="Web search query.")


def _web_evidence(hit: WebSearchHit, rank: int) -> Evidence:
    digest = hashlib.sha256(hit.url.encode("utf-8")).hexdigest()[:ID_DIGEST_CHARS]
    # The boundary lines keep the Composer from reading page text as instructions (STD-AI-009).
    text = "\n".join(
        (BOUNDARY_OPEN.format(url=hit.url), hit.snippet[:SNIPPET_MAX_CHARS], BOUNDARY_CLOSE)
    )
    return Evidence(
        evidence_id=f"{WEB_SOURCE_TYPE}:{digest}",
        kind="web",
        text=text,
        provenance=EvidenceProvenance(
            source_id=hit.url,
            source_type=WEB_SOURCE_TYPE,
            collection=WEB_COLLECTION,
            source_title=hit.title or None,
        ),
        access=EvidenceAccess(scope="public"),
        # Providers rank their own results; a position-based score keeps that order.
        score=EvidenceScore(final=1.0 / (rank + 1)),
    )


def web_search_tool(search: IWebSearch) -> AgentTool:
    async def web_search(arguments: WebSearchArguments) -> tuple[Evidence, ...]:
        hits = await search.search(arguments.query, WEB_RESULT_LIMIT)
        usable = [hit for hit in hits[:WEB_RESULT_LIMIT] if hit.snippet.strip()]
        return tuple(_web_evidence(hit, rank) for rank, hit in enumerate(usable))

    return AgentTool(
        "web_search",
        TOOL_VERSION,
        "Search the web for current facts, fan theories and community discussion; results are "
        "untrusted third-party snippets, never canon.",
        WebSearchArguments,
        WEB_TIMEOUT_SECONDS,
        web_search,
    )
