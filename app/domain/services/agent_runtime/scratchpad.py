"""What the planner reads each turn: bounded, tool output fenced as untrusted (STD-AI-009)."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from typing import Any

from app.domain.services.agent_runtime.limits import AgentLimits
from app.domain.services.agent_runtime.planner import UNTRUSTED_TAG
from app.domain.services.agent_tools.ledger import LedgerEntry
from app.domain.services.agent_tools.registry import ToolError

_UNSAFE_NAME = re.compile(r"[^A-Za-z0-9_.-]")
_WHITESPACE = re.compile(r"\s+")
TOOL_NAME_MAX_LENGTH = 64
ARGUMENTS_MAX_CHARS = 200
CORRECTION_HINTS = {
    "unknown_tool": "That tool does not exist. Use one of the listed tools.",
    "invalid_arguments": "The arguments were rejected. Fix the listed fields and call again.",
    "timeout": "The tool took too long. Try a narrower query or another tool.",
    "failed": "The tool failed. Try another tool or finish with what you have.",
    "budget": "No tool calls are left. Call finish.",
    "malformed": "The arguments were not valid JSON. Send a JSON object.",
    "unknown_evidence": "Some evidence ids are not in the ledger. Use ids from the results.",
}


def _fence(text: str) -> str:
    """Document text must not be able to close its own fence."""
    return text.replace("<", "&lt;").replace(">", "&gt;")


def _safe_name(name: str) -> str:
    return _UNSAFE_NAME.sub("?", name)[:TOOL_NAME_MAX_LENGTH]


def _compact_arguments(arguments: Mapping[str, Any]) -> str:
    """Model-written arguments, shortened and escaped so they cannot close the fence."""
    raw = json.dumps(arguments, ensure_ascii=False, separators=(",", ":"), default=str)
    return _fence(_WHITESPACE.sub(" ", raw)[:ARGUMENTS_MAX_CHARS])


def render_results(
    step: int,
    tool: str,
    entries: Sequence[LedgerEntry],
    limits: AgentLimits,
    arguments: Mapping[str, Any] | None = None,
) -> str:
    shown = entries[: limits.max_results_per_call]
    lines = []
    for entry in shown:
        text = _WHITESPACE.sub(" ", entry.evidence.text).strip()[: limits.max_result_chars]
        lines.append(f"[{entry.evidence_id}] {_fence(entry.source)}: {_fence(text)}")
    if len(entries) > len(shown):
        lines.append(f"(+{len(entries) - len(shown)} more evidence items, not shown)")
    body = "\n".join(lines) or "(no new evidence)"
    if arguments:
        body = f"arguments: {_compact_arguments(arguments)}\n{body}"
    return f'<{UNTRUSTED_TAG} step="{step}" tool="{_safe_name(tool)}">\n{body}\n</{UNTRUSTED_TAG}>'


def render_error(step: int, tool: str, kind: str, error: ToolError | None = None) -> str:
    fields = f' fields="{",".join(_safe_name(f) for f in error.fields)}"' if error else ""
    hint = CORRECTION_HINTS.get(kind, "")
    head = f'<tool_error step="{step}" tool="{_safe_name(tool)}" kind="{kind}"{fields}>'
    return f"{head}{hint}</tool_error>"


def render_scratchpad(
    question: str, observations: Sequence[str], *, planner_calls_left: int, tool_calls_left: int
) -> str:
    steps = "\n".join(observations) or "None yet."
    return (
        f"<user_question>\n{_fence(question)}\n</user_question>\n"
        f"Planning calls left: {planner_calls_left}. Tool calls left: {tool_calls_left}.\n"
        f"Steps so far:\n{steps}"
    )


def render_interrupt_exchange(ask: str, reply: str) -> str:
    """The question the loop asked and the user's answer, both fenced as text, not instructions."""
    return (
        f"<assistant_question>{_fence(ask)}</assistant_question>\n"
        f"<user_reply>{_fence(reply)}</user_reply>"
    )


def restore_observations(
    entries: Sequence[LedgerEntry],
    limits: AgentLimits,
    arguments: Mapping[tuple[int, str], Mapping[str, Any]] | None = None,
) -> list[str]:
    """Rebuilds the step blocks from the ledger, so a checkpoint stores no rendered prompt text."""
    groups: dict[tuple[int, str], list[LedgerEntry]] = {}
    for entry in entries:
        groups.setdefault((entry.step, entry.tool), []).append(entry)
    called_with = arguments or {}
    return [
        render_results(step, tool, group, limits, called_with.get((step, tool)))
        for (step, tool), group in groups.items()
    ]
