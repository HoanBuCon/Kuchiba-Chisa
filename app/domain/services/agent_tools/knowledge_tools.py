"""Appendix D tools that wrap the existing knowledge services without new retrieval logic."""

from __future__ import annotations

import logging

from pydantic import BaseModel, ConfigDict, Field

from app.domain.interfaces.embedding_provider import (
    EmbeddingUnavailableError,
    IEmbeddingProvider,
)
from app.domain.models.evidence import Evidence
from app.domain.services.agent_tools.registry import AgentTool, ToolRegistry
from app.domain.services.knowledge.advanced_retrieval import AdvancedRetrieval
from app.domain.services.knowledge.lore_search import (
    ILoreIndex,
    LoreSearchService,
    to_evidence,
)
from app.domain.services.knowledge.structured_tools import StructuredTools

TOOL_VERSION = "1"
QUERY_PREFIX = "query: "
DIALOGUE_LIMIT = 8
QUERY_MAX_LENGTH = 300
NAME_MAX_LENGTH = 120
# Search tools call the embedder, reranker and translator, so they get more time than lookups.
SEARCH_TIMEOUT_SECONDS = 20.0
LOOKUP_TIMEOUT_SECONDS = 5.0

log = logging.getLogger(__name__)


class _Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class QueryArguments(_Arguments):
    query: str = Field(min_length=1, max_length=QUERY_MAX_LENGTH, description="Question to search.")


class DialogueArguments(QueryArguments):
    quest: str | None = Field(default=None, max_length=NAME_MAX_LENGTH)
    speaker: str | None = Field(default=None, max_length=NAME_MAX_LENGTH)
    location: str | None = Field(default=None, max_length=NAME_MAX_LENGTH)


class NameArguments(_Arguments):
    name: str = Field(min_length=1, max_length=NAME_MAX_LENGTH)


class ListQuestsArguments(_Arguments):
    location: str | None = Field(default=None, max_length=NAME_MAX_LENGTH)
    chapter: str | None = Field(default=None, max_length=NAME_MAX_LENGTH)
    character: str | None = Field(default=None, max_length=NAME_MAX_LENGTH)


class DialogueSearch:
    """Dialogue passages on demand; the speaker narrows by entity mention (ADV-005)."""

    def __init__(self, index: ILoreIndex, embedder: IEmbeddingProvider) -> None:
        self._index = index
        self._embedder = embedder

    async def search(self, arguments: DialogueArguments) -> tuple[Evidence, ...]:
        # The index has no quest or location filter, so they sharpen the query text instead.
        parts = (arguments.query, arguments.quest, arguments.location)
        text = " ".join(part for part in parts if part)
        vector = await self._query_vector(text)
        mentioned = (arguments.speaker,) if arguments.speaker else ()
        hits = await self._index.search(
            text, vector, own_titles=(), mentioned=mentioned, limit=DIALOGUE_LIMIT
        )
        return tuple(to_evidence(hit, hit.score) for hit in hits)

    async def _query_vector(self, text: str) -> list[float]:
        try:
            return await self._embedder.embed_text(text, prefix=QUERY_PREFIX)
        except EmbeddingUnavailableError:
            # An empty vector makes the index search lexically only (REL-005).
            log.warning("Dialogue search degraded", extra={"degraded": ["embedding_unavailable"]})
            return []


def _single(evidence: Evidence | None) -> tuple[Evidence, ...]:
    return () if evidence is None else (evidence,)


def build_knowledge_registry(
    *,
    retrieval: AdvancedRetrieval,
    search: LoreSearchService,
    structured: StructuredTools,
    dialogue: DialogueSearch,
) -> ToolRegistry:
    """Only read-only services go in, so no registered tool can write (AGT-003)."""

    async def advanced_rag(arguments: QueryArguments) -> tuple[Evidence, ...]:
        return (await retrieval.retrieve(arguments.query)).evidence

    async def search_lore(arguments: QueryArguments) -> tuple[Evidence, ...]:
        return (await search.search(arguments.query)).evidence

    async def search_dialogue(arguments: DialogueArguments) -> tuple[Evidence, ...]:
        return await dialogue.search(arguments)

    async def get_entity(arguments: NameArguments) -> tuple[Evidence, ...]:
        return _single(structured.get_entity(arguments.name))

    async def get_quest(arguments: NameArguments) -> tuple[Evidence, ...]:
        return _single(structured.get_quest(arguments.name))

    async def list_quests(arguments: ListQuestsArguments) -> tuple[Evidence, ...]:
        return structured.list_quests(
            location=arguments.location,
            chapter=arguments.chapter,
            character=arguments.character,
        )

    return ToolRegistry(
        (
            AgentTool(
                "advanced_rag",
                TOOL_VERSION,
                "Answer a lore question with the full retrieval flow; returns reranked evidence.",
                QueryArguments,
                SEARCH_TIMEOUT_SECONDS,
                advanced_rag,
            ),
            AgentTool(
                "search_lore",
                TOOL_VERSION,
                "Search canon lore passages for a query.",
                QueryArguments,
                SEARCH_TIMEOUT_SECONDS,
                search_lore,
            ),
            AgentTool(
                "search_dialogue",
                TOOL_VERSION,
                "Search character dialogue; results are what a speaker said, not canon facts.",
                DialogueArguments,
                SEARCH_TIMEOUT_SECONDS,
                search_dialogue,
            ),
            AgentTool(
                "get_entity",
                TOOL_VERSION,
                "Get the profile card of a named entity.",
                NameArguments,
                LOOKUP_TIMEOUT_SECONDS,
                get_entity,
            ),
            AgentTool(
                "list_quests",
                TOOL_VERSION,
                "List quests filtered by location, chapter and character; needs at least one.",
                ListQuestsArguments,
                LOOKUP_TIMEOUT_SECONDS,
                list_quests,
            ),
            AgentTool(
                "get_quest",
                TOOL_VERSION,
                "Get the full card of a quest by its title.",
                NameArguments,
                LOOKUP_TIMEOUT_SECONDS,
                get_quest,
            ),
        )
    )
