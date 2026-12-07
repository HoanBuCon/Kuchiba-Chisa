"""Pending Agentic interrupt per thread, kept in Redis until it is answered or expires (AGT-008)."""

from __future__ import annotations

import json
import logging
from typing import Any
from uuid import UUID

from pydantic import ValidationError

from app.domain.interfaces.agent_runtime import AgentCheckpoint, StepArguments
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
        "arguments": [
            {"step": a.step, "tool": a.tool, "arguments": a.arguments}
            for a in checkpoint.arguments
        ],
    }


def _load(data: dict[str, Any]) -> AgentCheckpoint:
    entries = tuple(
        LedgerEntry(Evidence.model_validate(e["evidence"]), e["tool"], e["step"])
        for e in data["entries"]
    )
    # Snapshots written before arguments were kept have no such key: they restore without them.
    arguments = tuple(
        StepArguments(a["step"], a["tool"], a["arguments"]) for a in data.get("arguments", ())
    )
    return AgentCheckpoint(
        data["question"],
        data["ask"],
        entries,
        data["step"],
        data["planner_calls"],
        data["tool_calls"],
        arguments,
    )


class RedisAgentCheckpointStore:
    def __init__(self, redis: Any) -> None:
        self._redis = redis

    async def put(self, thread_id: UUID, checkpoint: AgentCheckpoint, ttl_seconds: int) -> None:
        await self._redis.set_json(_key(thread_id), _dump(checkpoint), ttl_seconds)

    async def take(self, thread_id: UUID) -> AgentCheckpoint | None:
        # One atomic read-and-delete: two replies at once cannot both resume the snapshot.
        raw = await self._redis.get_and_delete(_key(thread_id))
        if raw is None:
            return None
        try:
            return _load(json.loads(raw))
        except (KeyError, TypeError, ValueError, ValidationError):
            # An unreadable snapshot must not block the thread; the reply is a new question.
            log.warning("agent checkpoint unreadable, dropped")
            return None

    async def discard(self, thread_id: UUID) -> bool:
        return await self._redis.remove(_key(thread_id))
