"""Versioned, read-only tool registry with typed failures (AGT-002, STD-AI-006, STD-AI-007)."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from enum import Enum
from typing import Any

from pydantic import BaseModel, ValidationError

from app.domain.interfaces.observability import (
    IOperationalTelemetry,
    NoopOperationalTelemetry,
    TelemetryDimensions,
    TraceOperation,
)
from app.domain.models.evidence import Evidence
from app.domain.observability.steps import register_tool_names
from app.domain.services.agent_tools.ledger import EvidenceLedger, LedgerEntry
from app.domain.services.agent_tools.tool_context import bind_tool_context

log = logging.getLogger(__name__)

MAX_TOOLS = 12


class ToolErrorKind(str, Enum):
    UNKNOWN_TOOL = "unknown_tool"
    INVALID_ARGUMENTS = "invalid_arguments"
    TIMEOUT = "timeout"
    FAILED = "failed"
    UNKNOWN_EVIDENCE = "unknown_evidence"
    NOT_EXPANDABLE = "not_expandable"
    DISABLED_FOR_LORE = "disabled_for_lore"


@dataclass(frozen=True)
class ToolError:
    kind: ToolErrorKind
    # Field paths only: never echo argument values back into planner-visible text.
    fields: tuple[str, ...] = ()


class ToolRejectedError(Exception):
    """A tool refuses a call the planner can fix, such as an evidence ID not in the ledger."""

    def __init__(self, error: ToolError) -> None:
        super().__init__(error.kind.value)
        self.error = error


@dataclass(frozen=True)
class ToolSpec:
    """What the planner may see: neutral description and JSON Schema, nothing internal."""

    name: str
    version: str
    description: str
    parameters: dict[str, Any]


@dataclass(frozen=True)
class ToolResult:
    tool: str
    entries: tuple[LedgerEntry, ...] = ()
    error: ToolError | None = None


ToolRun = Callable[[Any], Awaitable[tuple[Evidence, ...]]]


@dataclass(frozen=True)
class AgentTool:
    """`run` closes over read ports only, so a tool cannot write by construction (AGT-003)."""

    name: str
    version: str
    description: str
    arguments: type[BaseModel]
    timeout_seconds: float
    run: ToolRun

    def spec(self) -> ToolSpec:
        return ToolSpec(
            self.name, self.version, self.description, self.arguments.model_json_schema()
        )


class ToolRegistry:
    def __init__(
        self, tools: tuple[AgentTool, ...] = (), telemetry: IOperationalTelemetry | None = None
    ) -> None:
        self._tools: dict[str, AgentTool] = {}
        self._telemetry: IOperationalTelemetry = telemetry or NoopOperationalTelemetry()
        for tool in tools:
            self.register(tool)

    def register(self, tool: AgentTool) -> None:
        if tool.name in self._tools:
            raise ValueError(f"tool already registered: {tool.name}")
        if len(self._tools) >= MAX_TOOLS:
            raise ValueError(f"the agent allows at most {MAX_TOOLS} tools")
        self._tools[tool.name] = tool

    def instrument(self, telemetry: IOperationalTelemetry) -> None:
        """Trace every tool run and allow its name as a span label, so a new tool needs no code."""
        self._telemetry = telemetry
        register_tool_names(spec.name for spec in self.specs())

    def specs(self) -> tuple[ToolSpec, ...]:
        return tuple(tool.spec() for tool in self._tools.values())

    def validate(self, name: str, raw_arguments: dict[str, Any]) -> ToolError | None:
        """Allowlist and schema check alone, so a call can be refused before anything runs."""
        parsed = self._parse(name, raw_arguments)
        return parsed if isinstance(parsed, ToolError) else None

    def _parse(
        self, name: str, raw_arguments: dict[str, Any]
    ) -> tuple[AgentTool, BaseModel] | ToolError:
        tool = self._tools.get(name)
        if tool is None:
            return ToolError(ToolErrorKind.UNKNOWN_TOOL)
        try:
            return tool, tool.arguments.model_validate(raw_arguments)
        except ValidationError as error:
            fields = tuple(".".join(str(part) for part in item["loc"]) for item in error.errors())
            return ToolError(ToolErrorKind.INVALID_ARGUMENTS, fields)

    async def execute(
        self, name: str, raw_arguments: dict[str, Any], *, step: int, ledger: EvidenceLedger
    ) -> ToolResult:
        # Only the name is a label: arguments and results never reach telemetry (MON-013).
        with self._telemetry.span(
            TraceOperation.EXECUTE_TOOL, TelemetryDimensions(tool=name)
        ) as span:
            result = await self._execute(name, raw_arguments, step=step, ledger=ledger)
            if result.error is None:
                span.set_status("ok")
            else:
                failure = "timeout" if result.error.kind is ToolErrorKind.TIMEOUT else "unknown"
                span.set_status("error", failure)
            return result

    async def _execute(
        self, name: str, raw_arguments: dict[str, Any], *, step: int, ledger: EvidenceLedger
    ) -> ToolResult:
        parsed = self._parse(name, raw_arguments)
        if isinstance(parsed, ToolError):
            return ToolResult(name, error=parsed)
        tool, arguments = parsed
        try:
            with bind_tool_context(ledger):
                evidence = await asyncio.wait_for(tool.run(arguments), tool.timeout_seconds)
        except ToolRejectedError as rejected:
            return ToolResult(name, error=rejected.error)
        except TimeoutError:
            return ToolResult(name, error=ToolError(ToolErrorKind.TIMEOUT))
        except Exception:
            # A tool bug or backend outage must end this call, not the whole turn.
            log.exception("agent tool failed: %s", name)
            return ToolResult(name, error=ToolError(ToolErrorKind.FAILED))
        return ToolResult(name, entries=ledger.record(name, step, evidence))
