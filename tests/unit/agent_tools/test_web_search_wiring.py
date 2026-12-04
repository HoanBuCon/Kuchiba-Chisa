"""Wiring of web_search into the Agentic turn: the lore flag and web text as context (AGT-006)."""

from dataclasses import replace
from uuid import uuid4

from pydantic import BaseModel, ConfigDict

from app.application.chat_turns import (
    EVENT_COMPLETED,
    EVENT_EVIDENCE,
    AdvancedTurnService,
    TurnRequest,
)
from app.domain.interfaces.web_search import WebSearchHit
from app.domain.models.thread import ChatMode
from app.domain.services.agent_tools.registry import AgentTool, ToolRegistry
from app.domain.services.agent_tools.tool_context import current_tool_context
from app.domain.services.agent_tools.web_tools import web_search_tool
from app.domain.services.knowledge.composer import ComposedAnswer
from tests.unit.agent_tools.test_agent_interrupt import ASK_CALL, Store
from tests.unit.agent_tools.test_agent_runtime import QueryArgs, _call, _evidence, _runtime
from tests.unit.test_chat_turns import Composer, Flow, Threads

LORE_QUESTION = "Tacet Field là gì?"
WEB_QUESTION = "Thời tiết hôm nay thế nào?"
SNIPPET = "Sunny all day."


class Linker:
    def __init__(self, entities_by_text: dict[str, tuple[str, ...]]) -> None:
        self.entities_by_text = entities_by_text

    def link(self, text: str) -> tuple[str, ...]:
        return self.entities_by_text.get(text, ())


class WebSearch:
    async def search(self, query: str, limit: int):
        return (WebSearchHit("https://example.com/w", "Weather", SNIPPET),)


class NoArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _registry(seen: list[bool]) -> ToolRegistry:
    async def probe(arguments: NoArgs):
        seen.append(current_tool_context().scope.lore_question)
        return ()

    async def lore(arguments: QueryArgs):
        return (_evidence("l:1"),)

    return ToolRegistry(
        (
            AgentTool("probe", "1", "n", NoArgs, 1.0, probe),
            AgentTool("advanced_rag", "1", "n", QueryArgs, 1.0, lore),
            web_search_tool(WebSearch()),
        )
    )


def _service(script, linker, registry, store=None):
    runtime, _, limits = _runtime(script, registry=registry, link=lambda q: ("Nobody",))
    composer = Composer()
    service = AdvancedTurnService(
        Threads(),
        Flow(),
        composer,
        agent=runtime,
        agent_limits=limits,
        agent_checkpoints=store,
        linker=linker,
    )
    return service, composer


def _request(message: str, thread_id=None) -> TurnRequest:
    base = TurnRequest(
        owner="u",
        channel="web",
        message=message,
        turn_id=uuid4(),
        mode_override=ChatMode.AGENTIC,
        can_use_agentic=True,
    )
    return replace(base, thread_id=thread_id)


async def _events(service, request):
    return [event async for event in service.run(request)]


async def test_lore_question_sets_the_lore_flag() -> None:
    seen: list[bool] = []
    linker = Linker({LORE_QUESTION: ("Tacet Field",)})
    service, _ = _service([[_call("probe", {})]], linker, _registry(seen))

    await _events(service, _request(LORE_QUESTION))

    assert seen and set(seen) == {True}


async def test_non_lore_question_leaves_the_lore_flag_off() -> None:
    seen: list[bool] = []
    service, _ = _service([[_call("probe", {})]], Linker({}), _registry(seen))

    await _events(service, _request(WEB_QUESTION))

    assert seen and set(seen) == {False}


async def test_lore_question_rejects_web_search() -> None:
    linker = Linker({LORE_QUESTION: ("Tacet Field",)})
    service, composer = _service(
        [[_call("web_search", {"query": "tacet"})]], linker, _registry([])
    )

    await _events(service, _request(LORE_QUESTION))

    assert all(not context["web"] for _, _, context in composer.calls)


async def test_resumed_turn_takes_the_flag_from_the_asked_question() -> None:
    seen: list[bool] = []
    store = Store()
    linker = Linker({LORE_QUESTION: ("Tacet Field",), "có": ()})
    service, _ = _service(
        [[ASK_CALL], [_call("probe", {})]], linker, _registry(seen), store=store
    )
    thread = await service._threads.create("u", "web", ChatMode.AGENTIC)

    await _events(service, _request(LORE_QUESTION, thread.id))
    await _events(service, _request("có", thread.id))

    assert seen and set(seen) == {True}


async def _web_turn(script, store=None):
    service, composer = _service(script, Linker({}), _registry([]), store=store)
    thread = await service._threads.create("u", "web", ChatMode.AGENTIC)
    events = await _events(service, _request(WEB_QUESTION, thread.id))
    return events, composer


async def test_web_text_reaches_the_composer_as_its_own_block_and_is_not_cited() -> None:
    events, composer = await _web_turn(
        [[_call("advanced_rag", {"query": "q"}), _call("web_search", {"query": "weather"})]]
    )

    _, lore, context = composer.calls[0]
    assert [item.evidence_id for item in lore] == ["l:1"]
    assert any(SNIPPET in block for block in context["web"])
    assert not any(SNIPPET in memory for memory in context["memories"])
    shown = [event.data["evidence_id"] for event in events if event.type == EVENT_EVIDENCE]
    assert shown == ["l:1"]


async def test_web_text_alone_answers_through_the_companion_without_citations() -> None:
    composer = Composer()
    asked: list[dict] = []

    async def companion(question, **context):
        asked.append(context)
        return ComposedAnswer("Trời nắng nè Senpai.", False, status="companion")

    composer.compose_companion = companion
    service, _ = _service([[_call("web_search", {"query": "weather"})]], Linker({}), _registry([]))
    service._composer = composer

    events = await _events(service, _request(WEB_QUESTION))

    assert composer.calls == []
    assert any(SNIPPET in block for block in asked[0]["web"])
    assert not [event for event in events if event.type == EVENT_EVIDENCE]
    done = events[-1]
    assert done.type == EVENT_COMPLETED
    assert done.data["citations"] == []
    assert events[0].data["lane"] == "agentic"


async def test_no_lore_and_no_web_still_abstains_through_the_grounded_composer() -> None:
    service, composer = _service([[_call("probe", {})]], Linker({}), _registry([]))

    await _events(service, _request(WEB_QUESTION))

    _, lore, context = composer.calls[0]
    assert lore == () and not context["web"]


async def test_web_evidence_is_not_persisted_in_the_checkpoint() -> None:
    store = Store()
    await _web_turn(
        [
            [_call("advanced_rag", {"query": "q"}), _call("web_search", {"query": "weather"})],
            [ASK_CALL],
        ],
        store=store,
    )

    saved = next(iter(store.saved.values()))[0]
    assert [entry.evidence_id for entry in saved.entries] == ["l:1"]
