"""Tool registry and evidence ledger: schemas, typed failures, ledger records (AGT-002..004)."""

import asyncio

import pytest
from pydantic import BaseModel, ConfigDict

from app.domain.ingestion.entity_linking import EntityLinker
from app.domain.ingestion.knowledge import Alias, Entity, KnowledgeBase, Quest
from app.domain.models.evidence import (
    Evidence,
    EvidenceAccess,
    EvidenceProvenance,
    EvidenceScore,
)
from app.domain.services.agent_tools.knowledge_tools import (
    DialogueArguments,
    DialogueSearch,
    build_knowledge_registry,
)
from app.domain.services.agent_tools.ledger import EvidenceLedger
from app.domain.services.agent_tools.registry import (
    MAX_TOOLS,
    AgentTool,
    ToolErrorKind,
    ToolRegistry,
)
from app.domain.services.knowledge.advanced_retrieval import AdvancedRetrieval
from app.domain.services.knowledge.lore_search import LoreHit, LoreSearchService
from app.domain.services.knowledge.question_router import QuestionRouter
from app.domain.services.knowledge.structured_tools import StructuredTools
from tests.unit.knowledge.test_lore_search import (
    DownEmbedder,
    Embedder,
    Index,
    Reranker,
    Translator,
)

VERSION = "v1"
KNOWLEDGE = KnowledgeBase(
    entities=(Entity(1, "Chisa", "resonator", {"attribute": "Havoc"}, None, None, None, None),),
    aliases=(Alias("Kuchiba Chisa", "Chisa", "other_language", "high"),),
    glossary=(),
    quests=(
        Quest(
            10, "First Light", {"chapter": "Chapter III"}, None, None, (), (), (), ("Honami",)
        ),
    ),
    locations=(),
)


def _hit(number: int, source_kind: str = "canon") -> LoreHit:
    return LoreHit(
        f"wiki:1:{number}", 1, "Chisa", f"text {number}", ("S",), VERSION, source_kind, 0.5
    )


def _build(dialogue_hits=()):
    dialogue_index = Index(list(dialogue_hits))
    search = LoreSearchService(
        Index([_hit(1)]),
        Embedder(),
        Translator("Where does Chisa study?"),
        EntityLinker.from_knowledge(KNOWLEDGE),
        [Reranker("jina", scores=[0.9])],
    )
    structured = StructuredTools(KNOWLEDGE, VERSION)
    retrieval = AdvancedRetrieval(
        search, structured, QuestionRouter(KNOWLEDGE), Index(list(dialogue_hits))
    )
    registry = build_knowledge_registry(
        retrieval=retrieval,
        search=search,
        structured=structured,
        dialogue=DialogueSearch(dialogue_index, Embedder()),
    )
    return registry, dialogue_index


def _evidence(evidence_id: str, version: str | None = VERSION) -> Evidence:
    return Evidence(
        evidence_id=evidence_id,
        kind="lore",
        text="text",
        provenance=EvidenceProvenance(
            source_id="s", source_type="canon", collection="c", source_version=version
        ),
        access=EvidenceAccess(scope="public"),
        score=EvidenceScore(final=1.0),
    )


class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str


def _tool(name: str, run=None, timeout: float = 1.0) -> AgentTool:
    async def default(arguments):
        return (_evidence(f"{name}:1"),)

    return AgentTool(name, "1", "neutral", _Args, timeout, run or default)


async def test_every_tool_publishes_a_json_schema_and_version() -> None:
    registry, _ = _build()

    specs = {spec.name: spec for spec in registry.specs()}

    assert set(specs) == {
        "advanced_rag",
        "search_lore",
        "search_dialogue",
        "get_entity",
        "list_quests",
        "get_quest",
    }
    for spec in specs.values():
        assert spec.version == "1"
        assert spec.parameters["type"] == "object"
        assert spec.parameters.get("additionalProperties") is False
    assert specs["advanced_rag"].parameters["required"] == ["query"]
    assert set(specs["search_dialogue"].parameters["properties"]) == {
        "query",
        "quest",
        "speaker",
        "location",
    }


async def test_unknown_tool_is_rejected_and_records_nothing() -> None:
    registry, _ = _build()
    ledger = EvidenceLedger()

    result = await registry.execute("delete_memory", {}, step=1, ledger=ledger)

    assert result.error.kind is ToolErrorKind.UNKNOWN_TOOL
    assert ledger.entries() == ()


@pytest.mark.parametrize(
    ("name", "arguments", "field"),
    [
        ("advanced_rag", {}, "query"),
        ("advanced_rag", {"query": ""}, "query"),
        ("advanced_rag", {"query": "x" * 301}, "query"),
        ("search_lore", {"query": "ok", "write": True}, "write"),
        ("get_entity", {"name": 5}, "name"),
        ("search_dialogue", {"query": "ok", "speaker": "y" * 121}, "speaker"),
    ],
)
async def test_invalid_arguments_are_rejected_without_running(name, arguments, field) -> None:
    registry, dialogue_index = _build()
    ledger = EvidenceLedger()

    result = await registry.execute(name, arguments, step=1, ledger=ledger)

    assert result.error.kind is ToolErrorKind.INVALID_ARGUMENTS
    assert field in result.error.fields
    assert ledger.entries() == ()
    assert dialogue_index.calls == []


async def test_invalid_arguments_never_reach_the_tool_body() -> None:
    ran = []

    async def spy(arguments):
        ran.append(arguments)
        return ()

    result = await ToolRegistry((_tool("spy", spy),)).execute(
        "spy", {"text": 5}, step=1, ledger=EvidenceLedger()
    )

    assert result.error.kind is ToolErrorKind.INVALID_ARGUMENTS
    assert ran == []


async def test_each_tool_returns_evidence_and_records_tool_and_step() -> None:
    registry, _ = _build()
    calls = [
        ("advanced_rag", {"query": "Where does Chisa study?"}),
        ("search_lore", {"query": "Where does Chisa study?"}),
        ("get_entity", {"name": "Kuchiba Chisa"}),
        ("list_quests", {"chapter": "Chapter III"}),
        ("get_quest", {"name": "First Light"}),
    ]

    for name, arguments in calls:
        ledger = EvidenceLedger()
        result = await registry.execute(name, arguments, step=3, ledger=ledger)
        assert result.error is None, name
        assert result.entries, name
        assert {(entry.tool, entry.step) for entry in ledger.entries()} == {(name, 3)}
        for entry in ledger.entries():
            assert isinstance(entry.evidence, Evidence)
            assert entry.access.scope == "public"
            assert entry.corpus_version == VERSION
            assert entry.source


async def test_a_passage_seen_twice_keeps_its_first_record() -> None:
    registry, _ = _build()
    ledger = EvidenceLedger()

    await registry.execute("search_lore", {"query": "Chisa"}, step=1, ledger=ledger)
    await registry.execute("advanced_rag", {"query": "Chisa"}, step=2, ledger=ledger)

    assert ledger.get("wiki:1:1").tool == "search_lore"
    assert ledger.get("wiki:1:1").step == 1


async def test_search_dialogue_returns_dialogue_evidence_with_speaker_filter() -> None:
    registry, index = _build([_hit(7, "dialogue")])
    ledger = EvidenceLedger()

    result = await registry.execute(
        "search_dialogue",
        {"query": "farewell", "speaker": "Chisa", "quest": "First Light"},
        step=2,
        ledger=ledger,
    )

    assert [entry.evidence.provenance.source_type for entry in result.entries] == ["dialogue"]
    text, _own, mentioned, _limit = index.calls[0]
    assert mentioned == ("Chisa",)
    assert "First Light" in text


async def test_only_ledger_evidence_is_citable_and_first_record_wins() -> None:
    ledger = EvidenceLedger()
    registry = ToolRegistry((_tool("a"), _tool("b")))

    await registry.execute("a", {"text": "x"}, step=1, ledger=ledger)
    await registry.execute("a", {"text": "x"}, step=2, ledger=ledger)

    assert ledger.is_citable("a:1")
    assert not ledger.is_citable("invented:9")
    assert [(entry.tool, entry.step) for entry in ledger.entries()] == [("a", 1)]


async def test_timeout_and_crash_are_typed_errors() -> None:
    async def slow(arguments):
        await asyncio.sleep(1)
        return ()

    async def boom(arguments):
        raise RuntimeError("secret detail")

    registry = ToolRegistry((_tool("slow", slow, timeout=0.01), _tool("boom", boom)))
    ledger = EvidenceLedger()

    slow_result = await registry.execute("slow", {"text": "x"}, step=1, ledger=ledger)
    boom_result = await registry.execute("boom", {"text": "x"}, step=1, ledger=ledger)

    assert slow_result.error.kind is ToolErrorKind.TIMEOUT
    assert boom_result.error.kind is ToolErrorKind.FAILED
    assert ledger.entries() == ()


def test_registry_refuses_more_than_twelve_tools_and_duplicates() -> None:
    registry = ToolRegistry(tuple(_tool(f"t{index}") for index in range(MAX_TOOLS)))

    with pytest.raises(ValueError, match="at most 12"):
        registry.register(_tool("one_too_many"))
    with pytest.raises(ValueError, match="already registered"):
        ToolRegistry((_tool("a"), _tool("a")))


async def test_dialogue_search_goes_sparse_only_when_embedding_is_down(caplog) -> None:
    index = Index([_hit(1)])
    arguments = DialogueArguments(query="what did she say")

    with caplog.at_level("WARNING", logger="app.domain.services.agent_tools.knowledge_tools"):
        found = await DialogueSearch(index, DownEmbedder()).search(arguments)

    assert index.vectors == [()]
    assert len(found) == 1
    assert [r.degraded for r in caplog.records] == [["embedding_unavailable"]]
    assert "what did she say" not in caplog.text
