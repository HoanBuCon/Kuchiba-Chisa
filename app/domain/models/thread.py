"""Threads and turns of the v2 chat (CONV-001, MODE-006)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid5

CHANNEL_THREAD_NAMESPACE = UUID("6f3c1d52-8a47-5e0b-9c21-4d7e8a10b3f6")


class ChatMode(StrEnum):
    ADVANCED = "advanced"
    AGENTIC = "agentic"


class DowngradeReason(StrEnum):
    NOT_ENTITLED = "not_entitled"
    ROLE_REVOKED = "role_revoked"
    CHANNEL_CEILING = "channel_ceiling"
    AGENTIC_BUSY = "agentic_busy"


@dataclass(frozen=True)
class ModeDecision:
    requested: ChatMode
    effective: ChatMode
    downgrade_reason: DowngradeReason | None = None


@dataclass(frozen=True)
class Thread:
    id: UUID
    owner_principal: str
    channel: str
    mode: ChatMode
    title: str | None
    created_at: datetime
    archived_at: datetime | None = None


def channel_thread_id(owner: str, tenant_id: str | None, channel_id: str) -> UUID:
    """One thread per person per channel, because a bot keeps no thread id (CONV-001)."""
    return uuid5(CHANNEL_THREAD_NAMESPACE, f"{tenant_id or ''}:{channel_id}:{owner}")


@dataclass(frozen=True)
class ThreadSummary:
    """Rolling summary of the turns up to and including `covered_turn_id` (CONV-002)."""

    summary: str
    version: int
    covered_turn_id: UUID


@dataclass(frozen=True)
class TurnRecord:
    """One exchange, with what it cost and the citations as they were (MODE-006, GRD-005)."""

    thread_id: UUID
    turn_id: UUID
    question: str
    answer: str
    mode_requested: ChatMode
    mode_effective: ChatMode
    lane: str
    status: str
    downgrade_reason: DowngradeReason | None = None
    llm_calls: int = 0
    tool_calls: int = 0
    input_tokens: int = 0
    cached_input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    citations: tuple[dict[str, Any], ...] = field(default=())
    degraded: tuple[str, ...] = ()


def resolve_mode(
    *,
    override: ChatMode | None,
    thread_mode: ChatMode | None,
    account_default: ChatMode | None,
    can_use_agentic: bool,
    channel_ceiling: ChatMode | None = None,
) -> ModeDecision:
    """Message, thread, account, then clamped by permission and channel (MODE-002, MODE-009)."""
    requested = override or thread_mode or account_default or ChatMode.ADVANCED
    if requested is not ChatMode.AGENTIC:
        return ModeDecision(requested, requested)
    if can_use_agentic and channel_ceiling is ChatMode.ADVANCED:
        # A ceiling only narrows: it lowers what the role allows and never raises it (MODE-009).
        return ModeDecision(requested, ChatMode.ADVANCED, DowngradeReason.CHANNEL_CEILING)
    if not can_use_agentic:
        # A thread already in agentic means the person held the role once (ROLE-007).
        inherited = override is None and thread_mode is ChatMode.AGENTIC
        reason = DowngradeReason.ROLE_REVOKED if inherited else DowngradeReason.NOT_ENTITLED
        return ModeDecision(requested, ChatMode.ADVANCED, reason)
    return ModeDecision(requested, requested)
