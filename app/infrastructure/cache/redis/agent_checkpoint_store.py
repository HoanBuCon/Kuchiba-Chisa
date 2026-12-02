"""Pending Agentic interrupt per thread, kept in Redis until it is answered or expires (AGT-008)."""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from pydantic import ValidationError

from app.domain.interfaces.agent_runtime import AgentCheckpoint
from app.domain.models.evidence import Evidence
from app.domain.services.agent_tools.ledger import LedgerEntry

log = logging.getLogger(__name__)
CHECKPOINT_PREFIX = "chat:v2:agent-checkpoint:"


def _key(thread_id: UUID) -> str:
    return f"{CHECKPOINT_PREFIX}{thread_id}"


def _dump(checkpoint: AgentCheckpoint) -> dict[str, Any]:
    return {
        "question": checkpoint.question,
        "ask": checkpoint.ask,
        "step": checkpoint.step,
        "planner_calls": checkpoint.planner_calls,
        "tool_calls": checkpoint.tool_calls,
        "entries": [
            {"tool": e.tool, "step": e.step, "evidence": e.evidence.model_dump(mode="json")}
            for e in checkpoint.entries
        ],
    }


def _load(data: dict[str, Any]) -> AgentCheckpoint:
    entries = tuple(
        LedgerEntry(Evidence.model_validate(e["evidence"]), e["tool"], e["step"])
        for e in data["entries"]
    )
    return AgentCheckpoint(
        data["question"],
        data["ask"],
        entries,
        data["step"],
        data["planner_calls"],
        data["tool_calls"],
    )


class RedisAgentCheckpointStore:
    def __init__(self, redis: Any) -> None:
        self._redis = redis

    async def put(self, thread_id: UUID, checkpoint: AgentCheckpoint, ttl_seconds: int) -> None:
        await self._redis.set_json(_key(thread_id), _dump(checkpoint), ttl_seconds)

    async def take(self, thread_id: UUID) -> AgentCheckpoint | None:
        data = await self._redis.get_json(_key(thread_id))
        if data is None:
            return None
        await self._redis.delete(_key(thread_id))
        try:
            return _load(data)
        except (KeyError, TypeError, ValidationError):
            # An unreadable snapshot must not block the thread; the reply is a new question.
            log.warning("agent checkpoint unreadable, dropped")
            return None

    async def discard(self, thread_id: UUID) -> bool:
        existed = await self._redis.get(_key(thread_id)) is not None
        await self._redis.delete(_key(thread_id))
        return existed
