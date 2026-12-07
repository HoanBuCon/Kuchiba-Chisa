"""Registries of pipeline steps, agent nodes and tool names that bound trace labels (MON-012)."""

from __future__ import annotations

import re
import threading
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum

_NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")
_MAX_NAME_LENGTH = 40


class StepKind(StrEnum):
    PREPARE = "prepare"
    ROUTE = "route"
    RETRIEVE = "retrieve"
    RERANK = "rerank"
    GENERATE = "generate"
    GUARD = "guard"
    PERSIST = "persist"
    DELIVER = "deliver"
    PLAN = "plan"
    ACT = "act"
    CHECK = "check"
    TOOL = "tool"


@dataclass(frozen=True, slots=True)
class PipelineStep:
    name: str
    kind: StepKind


_lock = threading.Lock()
_steps: dict[str, StepKind] = {}
_agent_nodes: set[str] = set()
_tool_names: set[str] = set()


def _validated(name: str) -> str:
    if len(name) > _MAX_NAME_LENGTH or not _NAME_PATTERN.fullmatch(name):
        raise ValueError(f"invalid trace name: {name!r}")
    return name


def register_step(name: str, kind: StepKind) -> PipelineStep:
    """Register a step once at import time; the same name and kind is a no-op."""
    _validated(name)
    with _lock:
        existing = _steps.setdefault(name, kind)
    if existing is not kind:
        raise ValueError(f"step {name!r} is already registered as {existing.value}")
    return PipelineStep(name=name, kind=kind)


def register_agent_node(name: str) -> str:
    _validated(name)
    with _lock:
        _agent_nodes.add(name)
    return name


def register_tool_names(names: Iterable[str]) -> None:
    validated = [_validated(name) for name in names]
    with _lock:
        _tool_names.update(validated)


def registered_step_names() -> frozenset[str]:
    with _lock:
        return frozenset(_steps)


def registered_agent_nodes() -> frozenset[str]:
    with _lock:
        return frozenset(_agent_nodes)


def registered_tool_names() -> frozenset[str]:
    with _lock:
        return frozenset(_tool_names)
