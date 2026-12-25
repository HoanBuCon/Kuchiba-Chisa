"""Ports of the self data export (data:export_self): what is read and where the job is kept."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any, Protocol
from uuid import UUID


@dataclass(frozen=True)
class ExportPage:
    """Rows of one archive member; consecutive pages of the same part belong together."""

    part: str
    rows: list[dict[str, Any]]


class IPersonalDataReader(Protocol):
    def pages(self, account_id: UUID) -> AsyncIterator[ExportPage]:
        """Every exportable row of this account, one part after another."""
        ...

    def exclusions(self) -> dict[str, str]:
        """Each column or table that is never exported, with the reason."""
        ...


class DataExportState(StrEnum):
    RUNNING = "running"
    READY = "ready"
    FAILED = "failed"


@dataclass(frozen=True)
class DataExportJobView:
    id: UUID
    state: DataExportState
    created_at: datetime
    completed_at: datetime | None


class IDataExportJobs(Protocol):
    async def lock(self, account_id: UUID) -> None:
        """Serialises requests of one account until the transaction ends."""
        ...

    async def ensure_owner(self, account_id: UUID) -> None:
        """A job row needs a `users` row, which `/clear` removes."""
        ...

    async def recent(self, account_id: UUID, since: datetime) -> list[DataExportJobView]:
        """This account's exports requested after `since`, newest first."""
        ...

    async def get(self, account_id: UUID, export_id: UUID) -> DataExportJobView | None: ...
