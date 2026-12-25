"""The Agentic loop as a LangGraph graph: plan, validate, act, check (ADR-0005, AGT-005)."""

from __future__ import annotations

import functools
from collections.abc import Awaitable, Callable, Sequence
from typing import Any, TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph

from app.domain.interfaces.agent_runtime import AgentCheckpoint, AgentRun, ProgressSink
from app.domain.interfaces.llm_provider import BaseLLMAdapter, LLMCallBudget
from app.domain.interfaces.observability import (
    IOperationalTelemetry,
    NoopOperationalTelemetry,
    TelemetryDimensions,
    TraceOperation,
)
from app.domain.observability.steps import register_agent_node
from app.domain.services.agent_runtime.limits import AgentLimits
from app.domain.services.agent_runtime.planner import AgentPlanner
from app.domain.services.agent_runtime.session import AgentSession, EntityCoverage
from app.domain.services.agent_tools.registry import ToolRegistry

NODE_PLAN = "plan"
NODE_VALIDATE = "validate"
NODE_ACT = "act"
NODE_CHECK = "check"
SESSION_KEY = "session"
# Four nodes per round and at most one round per planner call, with headroom.
RECURSION_LIMIT = 64


class _State(TypedDict, total=False):
    # The session owns the data; the state only gives LangGraph something to checkpoint later.
    round: int


def _session(config: RunnableConfig) -> AgentSession:
    session: AgentSession = config["configurable"][SESSION_KEY]
    return session


async def _plan(state: _State, config: RunnableConfig) -> _State:
    await _session(config).plan()
    return {"round": state.get("round", 0) + 1}


async def _validate(state: _State, config: RunnableConfig) -> None:
    _session(config).validate()


async def _act(state: _State, config: RunnableConfig) -> None:
    await _session(config).act()


async def _check(state: _State, config: RunnableConfig) -> None:
    _session(config).check()


def _after_plan(state: _State, config: RunnableConfig) -> str:
    return END if _session(config).stop else NODE_VALIDATE


def _after_validate(state: _State, config: RunnableConfig) -> str:
    session = _session(config)
    if session.stop:
        return END
    return NODE_ACT if session.pending else NODE_PLAN


def _after_check(state: _State, config: RunnableConfig) -> str:
    return END if _session(config).stop else NODE_PLAN


_NODES: dict[str, Callable[..., Awaitable[_State | None]]] = {
    NODE_PLAN: _plan,
    NODE_VALIDATE: _validate,
    NODE_ACT: _act,
    NODE_CHECK: _check,
}


def _traced(
    name: str, node: Callable[..., Awaitable[_State | None]], telemetry: IOperationalTelemetry
) -> Callable[..., Awaitable[_State | None]]:
    """Wrap a node in an `agent.node` span, so a node added later is traced with no extra code."""
    register_agent_node(name)

    @functools.wraps(node)
    async def run(*args: Any, **kwargs: Any) -> _State | None:
        with telemetry.span(TraceOperation.AGENT_NODE, TelemetryDimensions(node=name)):
            return await node(*args, **kwargs)

    return run


def _compile(telemetry: IOperationalTelemetry) -> Any:
    graph = StateGraph(_State)
    for name, node in _NODES.items():
        graph.add_node(name, _traced(name, node, telemetry))
    graph.add_edge(START, NODE_PLAN)
    graph.add_conditional_edges(NODE_PLAN, _after_plan, [NODE_VALIDATE, END])
    graph.add_conditional_edges(NODE_VALIDATE, _after_validate, [NODE_ACT, NODE_PLAN, END])
    graph.add_edge(NODE_ACT, NODE_CHECK)
    graph.add_conditional_edges(NODE_CHECK, _after_check, [NODE_PLAN, END])
    # No LangGraph checkpointer: the interrupt saves its own small snapshot (AGT-008).
    return graph.compile()


class LangGraphAgentRuntime:
    def __init__(
        self,
        registry: ToolRegistry,
        llm: BaseLLMAdapter,
        limits: AgentLimits,
        link_entities: Callable[[str], Sequence[str]],
        telemetry: IOperationalTelemetry | None = None,
    ) -> None:
        self._registry = registry
        self._planner = AgentPlanner(llm)
        self._limits = limits
        self._link_entities = link_entities
        self._graph = _compile(telemetry or NoopOperationalTelemetry())

    async def run(
        self,
        question: str,
        budget: LLMCallBudget,
        progress: ProgressSink | None = None,
        *,
        resume: AgentCheckpoint | None = None,
        can_ask: bool = False,
    ) -> AgentRun:
        # The reply may name the entity the first question left out.
        covered = f"{resume.question} {question}" if resume else question
        session = AgentSession(
            question,
            self._registry,
            self._planner,
            self._limits,
            budget,
            EntityCoverage(covered, self._link_entities),
            progress,
            resume=resume,
            reply=question,
            can_ask=can_ask,
        )
        config: RunnableConfig = {
            "configurable": {SESSION_KEY: session},
            "recursion_limit": RECURSION_LIMIT,
        }
        await self._graph.ainvoke({}, config)
        return session.result()
