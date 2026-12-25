"""Agentic loop tracing: nesting, tool names and no content in telemetry (MON-010, MON-013)."""

from dataclasses import replace
from uuid import uuid4

from opentelemetry.sdk.trace import ReadableSpan

from app.application.chat_turns import TurnRequest
from app.domain.models.thread import ChatMode
from app.domain.observability.steps import registered_agent_nodes, registered_tool_names
from app.domain.services.agent_runtime.limits import AgentLimits
from app.domain.services.agent_tools.ledger import EvidenceLedger
from app.domain.services.agent_tools.registry import AgentTool, ToolRegistry
from app.infrastructure.agent import langgraph_runtime
from app.infrastructure.agent.langgraph_runtime import LangGraphAgentRuntime
from tests.support.fakes import turn_service
from tests.support.otel_capture import OtelCapture
from tests.unit.agent_tools.test_agent_runtime import QueryArgs, ScriptedLlm, _rag, _registry
from tests.unit.test_chat_turns import Composer, Flow, Threads

CANARY = "CANARY-7f3a-secret@example.com"


def _traced_runtime(script, capture: OtelCapture):
    registry, _ = _registry()
    registry.instrument(capture.telemetry)
    limits = AgentLimits()
    llm = ScriptedLlm(script)
    return LangGraphAgentRuntime(registry, llm, limits, lambda q: (), capture.telemetry), limits


def _parent_name(span: ReadableSpan, spans: list[ReadableSpan]) -> str | None:
    by_id = {s.context.span_id: s for s in spans}
    parent = by_id.get(span.parent.span_id) if span.parent else None
    return parent.name if parent else None


async def test_a_run_nests_nodes_and_tools_under_invoke_agent() -> None:
    capture = OtelCapture()
    runtime, limits = _traced_runtime([[_rag(CANARY)]], capture)
    service = turn_service(
        Threads(),
        Flow(),
        Composer(),
        agent=runtime,
        agent_limits=limits,
        telemetry=capture.telemetry,
    )
    request = TurnRequest(
        owner="u", channel="web", message=f"Tacet Field là gì? {CANARY}", turn_id=uuid4()
    )

    _ = [
        event
        async for event in service.run(
            replace(request, mode_override=ChatMode.AGENTIC, can_use_agentic=True)
        )
    ]

    spans = capture.spans()
    (invoke,) = capture.spans_named("invoke_agent")
    assert invoke.attributes["chisa.outcome"] == "sufficient"
    assert invoke.attributes["chisa.status"] == "ok"
    nodes = capture.spans_named("agent.node")
    assert [s.attributes["chisa.node"] for s in nodes][:3] == ["plan", "validate", "act"]
    assert {_parent_name(s, spans) for s in nodes} == {"invoke_agent"}
    (tool,) = capture.spans_named("execute_tool")
    assert tool.attributes["gen_ai.tool.name"] == "advanced_rag"
    act = next(s for s in nodes if s.attributes["chisa.node"] == "act")
    assert tool.parent.span_id == act.context.span_id
    assert CANARY not in capture.attribute_text()


async def test_invoke_agent_is_a_child_of_the_chat_turn_span() -> None:
    capture = OtelCapture()
    runtime, limits = _traced_runtime([[_rag()]], capture)
    service = turn_service(
        Threads(),
        Flow(),
        Composer(),
        agent=runtime,
        agent_limits=limits,
        telemetry=capture.telemetry,
    )
    request = TurnRequest(
        owner="u",
        channel="web",
        message="Tacet Field là gì?",
        turn_id=uuid4(),
        mode_override=ChatMode.AGENTIC,
        can_use_agentic=True,
    )

    _ = [event async for event in service.run(request)]

    spans = capture.spans()
    (invoke,) = capture.spans_named("invoke_agent")
    (root,) = capture.spans_named("chat.turn")
    assert _parent_name(invoke, spans) == "chat.turn"
    assert invoke.parent.span_id == root.context.span_id


def _ancestor_names(span: ReadableSpan, spans: list[ReadableSpan]) -> list[str]:
    by_id = {s.context.span_id: s for s in spans}
    chain: list[str] = []
    while span.parent is not None and span.parent.span_id in by_id:
        span = by_id[span.parent.span_id]
        chain.append(span.name)
    return chain


async def test_an_agentic_turn_is_one_trace_rooted_at_chat_turn() -> None:
    capture = OtelCapture()
    runtime, limits = _traced_runtime([[_rag(CANARY)]], capture)
    service = turn_service(
        Threads(),
        Flow(),
        Composer(),
        agent=runtime,
        agent_limits=limits,
        telemetry=capture.telemetry,
    )
    request = TurnRequest(
        owner="u",
        channel="web",
        message=f"Tacet Field là gì? {CANARY}",
        turn_id=uuid4(),
        mode_override=ChatMode.AGENTIC,
        can_use_agentic=True,
    )

    _ = [event async for event in service.run(request)]

    spans = capture.spans()
    (root,) = capture.spans_named("chat.turn")
    assert {s.context.trace_id for s in spans} == {root.context.trace_id}
    (tool,) = capture.spans_named("execute_tool")
    assert _ancestor_names(tool, spans) == ["agent.node", "invoke_agent", "chat.turn"]
    assert all(s.parent is not None for s in spans if s is not root)
    assert CANARY not in capture.attribute_text()


async def test_a_failing_tool_marks_its_span_without_leaking_its_error() -> None:
    capture = OtelCapture()

    async def broken(arguments):
        raise RuntimeError(CANARY)

    registry = ToolRegistry((AgentTool("search_lore", "1", "neutral", QueryArgs, 1.0, broken),))
    registry.instrument(capture.telemetry)

    result = await registry.execute(
        "search_lore", {"query": CANARY}, step=1, ledger=EvidenceLedger()
    )

    assert result.error is not None
    (tool,) = capture.spans_named("execute_tool")
    assert tool.attributes["chisa.status"] == "error"
    assert CANARY not in capture.attribute_text()


async def test_an_unknown_tool_name_collapses_to_other() -> None:
    capture = OtelCapture()
    registry, _ = _registry()
    registry.instrument(capture.telemetry)

    await registry.execute("not_a_tool", {}, step=1, ledger=EvidenceLedger())

    (tool,) = capture.spans_named("execute_tool")
    assert tool.attributes["gen_ai.tool.name"] == "other"


def test_every_graph_node_is_wrapped_and_registered() -> None:
    capture = OtelCapture()
    runtime, _ = _traced_runtime([[_rag()]], capture)

    graph_nodes = set(runtime._graph.get_graph().nodes) - {"__start__", "__end__"}

    assert graph_nodes == set(langgraph_runtime._NODES)
    assert graph_nodes <= registered_agent_nodes()


def test_tool_names_come_from_the_registry() -> None:
    capture = OtelCapture()
    _traced_runtime([[_rag()]], capture)

    assert {"advanced_rag", "search_lore"} <= registered_tool_names()
