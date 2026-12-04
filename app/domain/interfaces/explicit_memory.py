"""Port for memory the user explicitly asked Chisa to keep (MEM-006)."""

from __future__ import annotations

from enum import StrEnum
from typing import Protocol


class RememberOutcome(StrEnum):
    STORED = "stored"
    NO_CONSENT = "no_consent"
    NOT_STORED = "not_stored"


class IExplicitMemoryWriter(Protocol):
    async def remember(
        self, owner: str, conversation_id: str, content: str, idempotency_key: str
    ) -> RememberOutcome:
        """Writes only with long-term memory consent; the same key never stores twice."""
        ...
