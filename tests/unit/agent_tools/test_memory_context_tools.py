"""`expand_context` and `recall_memory`: ledger-only expansion, owner scope (MEM-003, MEM-007)."""

import pytest
from pydantic import BaseModel, ConfigDict

from app.application.chat_turns import EVENT_EVIDENCE
from app.domain.interfaces.personal_context import RecalledMemory
from app.domain.models.evidence import (
    Evidence,
    EvidenceAccess,
    EvidenceProvenance,
    EvidenceScore,
)
from app.domain.models.thread import ChatMode
from app.domain.services.agent_runtime.limits import AgentLimits
from app.domain.services.agent_tools.ledger import EvidenceLedger
from app.domain.services.agent_tools.memory_context_tools import (
    EXPANDED_MAX_CHARS,
    MEMORY_LIMIT,
    MEMORY_MAX_CHARS,
    memory_context_tools,
)
from app.domain.services.agent_tools.registry import (
    MAX_TOOLS,
    AgentTool,
    ToolErrorKind,
    ToolRegistry,
)
from app.domain.services.agent_tools.tool_context import (
    TurnScope,
    bind_turn_scope,
    current_tool_context,
)
from app.domain.services.knowledge.lore_search import LoreHit
from app.infrastructure.agent.langgraph_runtime import LangGraphAgentRuntime
from tests.unit.agent_tools.test_agent_runtime import (
    ScriptedLlm,
    _call,
    _events,
    _request,
    _runtime,
    _service,
)

OWNER = "discord:1:42"


def _hit(offset: int, text: str | None = None) -> LoreHit:
    return LoreHit(
        f"wiki:7:{offset}", 7, "Page", text or f"chunk {offset}", ("S",), "v1", "canon", 0.0, offset
    )


class Neighbours:
    def __init__(self, hits: list[LoreHit]) -> None:
        self.hits = hits
        self.calls: list[tuple[int, int, int]] = []

    async def neighbours(self, page_id: int, first: int, last: int) -> list[LoreHit]:
        self.calls.append((page_id, first, last))
        return [hit for hit in self.hits if first <= hit.offset <= last]


class Recall:
    def __init__(self, memories: tuple[RecalledMemory, ...] = ()) -> None:
        self.memories = memories
        self.calls: list[tuple[str, str]] = []

    async def recall(self, owner: str, query: str) -> tuple[RecalledMemory, ...]:
        self.calls.append((owner, query))
        return self.memories


def _lore(evidence_id: str = "wiki:7:1", chunk_index: int | None = 1, **changes) -> Evidence:
    provenance = EvidenceProvenance(
        source_id="Page",
        source_type=changes.pop("source_type", "canon"),
        collection="lore_canon",
        page_id=changes.pop("page_id", 7),
        chunk_index=chunk_index,
    )
    return Evidence(
        evidence_id=evidence_id,
        kind="lore",
        text="short",
        provenance=provenance,
        access=EvidenceAccess(scope="public"),
        score=EvidenceScore(final=0.5),
    )


def _registry(neighbours=None, recall=None) -> ToolRegistry:
    tools = memory_context_tools(
        neighbours=neighbours or Neighbours([_hit(0), _hit(1), _hit(2), _hit(3)]),
        recall=recall or Recall(),
    )
    return ToolRegistry(tools)


def _ledger(*evidence: Evidence) -> EvidenceLedger:
    ledger = EvidenceLedger()
    ledger.record("seed", 1, evidence)
    return ledger


async def _expand(registry: ToolRegistry, ledger: EvidenceLedger, evidence_id: str):
    return await registry.execute(
        "expand_context", {"evidence_id": evidence_id}, step=2, ledger=ledger
    )


async def _recall(registry: ToolRegistry, scope: TurnScope | None, query: str = "pet"):
    ledger = EvidenceLedger()
    if scope is None:
        return await registry.execute("recall_memory", {"query": query}, step=1, ledger=ledger)
    with bind_turn_scope(scope):
        return await registry.execute("recall_memory", {"query": query}, step=1, ledger=ledger)


async def test_expand_context_returns_the_neighbouring_passages_under_a_new_id() -> None:
    neighbours = Neighbours([_hit(0), _hit(1), _hit(2), _hit(3)])
    result = await _expand(_registry(neighbours), _ledger(_lore()), "wiki:7:1")

    assert result.error is None
    (entry,) = result.entries
    assert neighbours.calls == [(7, 0, 2)]
    assert entry.evidence.text == "chunk 0\n\nchunk 1\n\nchunk 2"
    assert entry.evidence_id == "wiki:7:1#context"
    assert entry.evidence.kind == "lore"
    assert entry.tool == "expand_context"


async def test_expand_context_clamps_the_window_at_the_first_passage() -> None:
    neighbours = Neighbours([_hit(0), _hit(1)])
    await _expand(_registry(neighbours), _ledger(_lore("wiki:7:0", chunk_index=0)), "wiki:7:0")

    assert neighbours.calls == [(7, 0, 1)]


async def test_expand_context_rejects_an_id_that_is_not_in_the_ledger() -> None:
    neighbours = Neighbours([_hit(1)])
    result = await _expand(_registry(neighbours), _ledger(_lore()), "wiki:9:9")

    assert result.error is not None
    assert result.error.kind is ToolErrorKind.UNKNOWN_EVIDENCE
    assert result.error.fields == ("evidence_id",)
    assert result.entries == ()
    assert neighbours.calls == []


@pytest.mark.parametrize(
    "evidence",
    [
        _lore("kb:v1:quest:3", chunk_index=None),
        _lore("wiki:7:d", source_type="dialogue"),
        _lore("wiki:x", page_id=None),
    ],
)
async def test_expand_context_rejects_evidence_without_a_canon_passage_position(evidence) -> None:
    result = await _expand(_registry(), _ledger(evidence), evidence.evidence_id)

    assert result.error is not None
    assert result.error.kind is ToolErrorKind.NOT_EXPANDABLE


async def test_expand_context_output_is_bounded() -> None:
    huge = Neighbours([_hit(1, "x" * (EXPANDED_MAX_CHARS * 2))])
    result = await _expand(_registry(huge), _ledger(_lore()), "wiki:7:1")

    assert len(result.entries[0].evidence.text) == EXPANDED_MAX_CHARS


async def test_expand_context_returns_nothing_when_the_index_has_no_neighbours() -> None:
    result = await _expand(_registry(Neighbours([])), _ledger(_lore()), "wiki:7:1")

    assert result.error is None and result.entries == ()


async def test_recall_memory_uses_the_turn_owner_and_marks_the_source_as_memory() -> None:
    recall = Recall((RecalledMemory("m1", "Senpai has a cat", 0.8),))
    result = await _recall(_registry(recall=recall), TurnScope(OWNER, is_guest=False), "pet")

    (entry,) = result.entries
    assert recall.calls == [(OWNER, "pet")]
    assert entry.evidence.kind == "memory"
    assert entry.evidence.provenance.source_type == "memory"
    assert entry.evidence.access == EvidenceAccess(scope="user", subject_id=OWNER)
    assert entry.evidence.text == "Senpai has a cat"
    assert entry.evidence_id == "memory:m1"


async def test_recall_memory_ignores_any_owner_in_the_arguments() -> None:
    recall = Recall()
    registry = _registry(recall=recall)

    with bind_turn_scope(TurnScope(OWNER, is_guest=False)):
        result = await registry.execute(
            "recall_memory", {"query": "x", "owner": "someone-else"}, step=1, ledger=_ledger()
        )

    assert result.error is not None and result.error.kind is ToolErrorKind.INVALID_ARGUMENTS
    assert recall.calls == []


async def test_recall_memory_returns_nothing_for_guests() -> None:
    recall = Recall((RecalledMemory("m1", "secret", 0.9),))
    result = await _recall(_registry(recall=recall), TurnScope("guest-1", is_guest=True))

    assert result.error is None and result.entries == ()
    assert recall.calls == []


async def test_recall_memory_returns_nothing_without_a_turn_scope() -> None:
    recall = Recall((RecalledMemory("m1", "secret", 0.9),))
    result = await _recall(_registry(recall=recall), None)

    assert result.entries == ()
    assert recall.calls == []


async def test_recall_memory_returns_nothing_when_the_port_reports_no_consent() -> None:
    result = await _recall(_registry(recall=Recall(())), TurnScope(OWNER, is_guest=False))

    assert result.error is None and result.entries == ()


async def test_recall_memory_output_is_bounded() -> None:
    many = tuple(
        RecalledMemory(f"m{index}", "y" * (MEMORY_MAX_CHARS * 2), 0.5)
        for index in range(MEMORY_LIMIT + 3)
    )
    result = await _recall(_registry(recall=Recall(many)), TurnScope(OWNER, is_guest=False))

    assert len(result.entries) == MEMORY_LIMIT
    assert all(len(entry.evidence.text) == MEMORY_MAX_CHARS for entry in result.entries)


def test_both_tools_fit_beside_the_knowledge_tools() -> None:
    knowledge_tools = 6
    added = memory_context_tools(neighbours=Neighbours([]), recall=Recall())
    assert knowledge_tools + len(added) <= MAX_TOOLS


def test_tool_context_is_unavailable_outside_the_registry() -> None:
    with pytest.raises(LookupError):
        current_tool_context()


class _SeedArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str


async def test_scope_and_ledger_reach_the_tools_through_the_real_graph() -> None:
    async def seed(arguments: _SeedArgs):
        return (_lore(),)

    recall = Recall((RecalledMemory("m1", "Senpai has a cat", 0.8),))
    registry = ToolRegistry(
        (AgentTool("seed", "1", "neutral", _SeedArgs, 1.0, seed),)
        + memory_context_tools(neighbours=Neighbours([_hit(0), _hit(1)]), recall=recall)
    )
    script = [
        [_call("seed", {"query": "q"})],
        [
            _call("expand_context", {"evidence_id": "wiki:7:1"}, "a"),
            _call("recall_memory", {"query": "cat"}, "b"),
        ],
    ]
    limits = AgentLimits()
    runtime = LangGraphAgentRuntime(registry, ScriptedLlm(script), limits, lambda q: ("Nobody",))

    with bind_turn_scope(TurnScope(OWNER, is_guest=False)):
        run = await runtime.run("What did I tell you?", limits.new_budget())

    assert {entry.evidence_id for entry in run.entries} >= {"wiki:7:1#context", "memory:m1"}
    # The scripted planner repeats its last step, so the call may recur; the owner never changes.
    assert recall.calls and set(recall.calls) == {(OWNER, "cat")}


class _QueryArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str


def _memory_evidence() -> Evidence:
    return Evidence(
        evidence_id="memory:m1",
        kind="memory",
        text="Senpai has a cat",
        provenance=EvidenceProvenance(
            source_id="memory:m1", source_type="memory", collection="memories"
        ),
        access=EvidenceAccess(scope="user", subject_id=OWNER),
        score=EvidenceScore(final=0.8),
    )


async def _agentic_turn(*evidence: Evidence):
    async def find(arguments: _QueryArgs):
        return evidence

    registry = ToolRegistry((AgentTool("find", "1", "neutral", _QueryArgs, 1.0, find),))
    runtime, _, limits = _runtime([[_call("find", {"query": "q"})]], registry=registry)
    service, _, composer = _service(runtime, limits)
    request = _request(mode_override=ChatMode.AGENTIC, can_use_agentic=True)
    events = await _events(service, request)
    return events, composer


async def test_memory_only_turn_is_not_grounded_lore() -> None:
    events, composer = await _agentic_turn(_memory_evidence())

    _, lore, context = composer.calls[0]
    assert lore == ()
    assert "Senpai has a cat" in context["memories"]
    assert not [event for event in events if event.type == EVENT_EVIDENCE]


async def test_memory_never_becomes_a_shown_citation_beside_lore() -> None:
    events, composer = await _agentic_turn(_lore("wiki:7:1"), _memory_evidence())

    _, lore, context = composer.calls[0]
    assert [item.evidence_id for item in lore] == ["wiki:7:1"]
    assert "Senpai has a cat" in context["memories"]
    shown = [event.data["evidence_id"] for event in events if event.type == EVENT_EVIDENCE]
    assert shown == ["wiki:7:1"]
