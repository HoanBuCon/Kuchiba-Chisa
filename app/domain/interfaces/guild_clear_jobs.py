"""Port for finding the durable guild-clear job of one guild (IAM-009, REL-004)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol


class GuildClearJobState(StrEnum):
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass(frozen=True)
class GuildClearJobView:
    job_id: uuid.UUID
    mode: str
    state: GuildClearJobState


class IGuildClearJobs(Protocol):
    async def lock(self, guild_id: str, mode: str) -> None:
        """Serialise concurrent requests for one guild and mode until the transaction ends."""
        ...

    async def ensure_owner(self, principal_id: uuid.UUID) -> None:
        """Create the inactive owner row the job table needs; member sweeps skip inactive users."""
        ...

    async def find_active(self, guild_id: str, mode: str) -> GuildClearJobView | None:
        """The queued or running job for this guild and mode, if any."""
        ...

    async def get(self, guild_id: str, job_id: uuid.UUID) -> GuildClearJobView | None:
        """The job only when it belongs to exactly this guild."""
        ...
