"""Appendix D `expand_context` and `recall_memory`: read-only, scoped to the turn (AGT-003)."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field

from app.domain.interfaces.personal_context import IMemoryRecall
from app.domain.models.evidence import (
    Evidence,
    EvidenceAccess,
    EvidenceProvenance,
    EvidenceScore,
)
from app.domain.services.agent_tools.registry import (
    AgentTool,
    ToolError,
    ToolErrorKind,
    ToolRejectedError,
)
from app.domain.services.agent_tools.tool_context import current_tool_context
from app.domain.services.knowledge.lore_search import LoreHit

TOOL_VERSION = "1"
EVIDENCE_ID_MAX_LENGTH = 200
QUERY_MAX_LENGTH = 300
NEIGHBOUR_RADIUS = 1
EXPANDED_MAX_CHARS = 6000
MEMORY_MAX_CHARS = 600
MEMORY_LIMIT = 5
MEMORY_SOURCE_TYPE = "memory"
MEMORY_COLLECTION = "memories"
CANON_SOURCE_TYPE = "canon"
EXPANDED_SUFFIX = "#context"
EXPAND_TIMEOUT_SECONDS = 5.0
RECALL_TIMEOUT_SECONDS = 10.0


class ILoreNeighbours(Protocol):
    async def neighbours(self, page_id: int, first: int, last: int) -> list[LoreHit]:
        """Canon passages of one page whose chunk position lies in `first..last`, in order."""
        ...


class _Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ExpandContextArguments(_Arguments):
    evidence_id: str = Field(min_length=1, max_length=EVIDENCE_ID_MAX_LENGTH)


class RecallMemoryArguments(_Arguments):
    query: str = Field(min_length=1, max_length=QUERY_MAX_LENGTH)


def _reject(kind: ToolErrorKind, field: str) -> ToolRejectedError:
    return ToolRejectedError(ToolError(kind, (field,)))


def _expandable(evidence: Evidence) -> bool:
    provenance = evidence.provenance
    return (
        provenance.source_type == CANON_SOURCE_TYPE
        and provenance.page_id is not None
        and provenance.chunk_index is not None
    )


def _joined(hits: Sequence[LoreHit]) -> str:
    return "\n\n".join(hit.text for hit in hits)[:EXPANDED_MAX_CHARS]


def _expand_tool(neighbours: ILoreNeighbours) -> AgentTool:
    async def expand_context(arguments: ExpandContextArguments) -> tuple[Evidence, ...]:
        entry = current_tool_context().ledger.get(arguments.evidence_id)
        if entry is None:
            raise _reject(ToolErrorKind.UNKNOWN_EVIDENCE, "evidence_id")
        evidence = entry.evidence
        if not _expandable(evidence):
            raise _reject(ToolErrorKind.NOT_EXPANDABLE, "evidence_id")
        provenance = evidence.provenance
        page_id, position = provenance.page_id, provenance.chunk_index
        if page_id is None or position is None:
            raise _reject(ToolErrorKind.NOT_EXPANDABLE, "evidence_id")
        first = max(0, position - NEIGHBOUR_RADIUS)
        hits = await neighbours.neighbours(page_id, first, position + NEIGHBOUR_RADIUS)
        if not hits:
            return ()
        # A new ID keeps the original passage citable as it was retrieved.
        return (
            evidence.model_copy(
                update={
                    "evidence_id": f"{evidence.evidence_id}{EXPANDED_SUFFIX}",
                    "text": _joined(hits),
                }
            ),
        )

    return AgentTool(
        "expand_context",
        TOOL_VERSION,
        "Get the surrounding passages of an evidence item already found, by its evidence_id.",
        ExpandContextArguments,
        EXPAND_TIMEOUT_SECONDS,
        expand_context,
    )


def _memory_evidence(owner: str, memory_id: str, text: str, score: float) -> Evidence:
    return Evidence(
        evidence_id=f"{MEMORY_SOURCE_TYPE}:{memory_id}",
        kind="memory",
        text=text[:MEMORY_MAX_CHARS],
        provenance=EvidenceProvenance(
            source_id=f"{MEMORY_SOURCE_TYPE}:{memory_id}",
            source_type=MEMORY_SOURCE_TYPE,
            collection=MEMORY_COLLECTION,
        ),
        access=EvidenceAccess(scope="user", subject_id=owner),
        score=EvidenceScore(final=score),
    )


def _recall_tool(recall: IMemoryRecall) -> AgentTool:
    async def recall_memory(arguments: RecallMemoryArguments) -> tuple[Evidence, ...]:
        scope = current_tool_context().scope
        # No scope or a guest means no owner to search for (MEM-007).
        if scope is None or scope.is_guest:
            return ()
        memories = await recall.recall(scope.memory_owner, arguments.query)
        return tuple(
            _memory_evidence(scope.memory_owner, memory.memory_id, memory.text, memory.score)
            for memory in memories[:MEMORY_LIMIT]
        )

    return AgentTool(
        "recall_memory",
        TOOL_VERSION,
        "Search what the current user told before; personal memory, never canon lore.",
        RecallMemoryArguments,
        RECALL_TIMEOUT_SECONDS,
        recall_memory,
    )


def memory_context_tools(
    *, neighbours: ILoreNeighbours, recall: IMemoryRecall
) -> tuple[AgentTool, ...]:
    return (_expand_tool(neighbours), _recall_tool(recall))
