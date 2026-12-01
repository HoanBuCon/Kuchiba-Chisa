"""Port for reading, verifying and exporting the admin audit log (SEC-ADM-007)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from app.domain.services.audit_chain import AuditRecord, ChainVerification


@dataclass(frozen=True, slots=True)
class AuditQuery:
    """Exact-match filters plus a half-open time range [since, until)."""

    action: str | None = None
    actor: str | None = None
    target: str | None = None
    since: datetime | None = None
    until: datetime | None = None


class IAdminAuditLog(ABC):
    @abstractmethod
    async def list_page(
        self, session: Any, query: AuditQuery, after_seq: int, limit: int
    ) -> list[AuditRecord]:
        """Rows matching the query with ``seq`` greater than ``after_seq``, ascending."""

    @abstractmethod
    async def verify(self, session: Any) -> ChainVerification:
        """Check the whole chain, not only the filtered rows."""

    @abstractmethod
    async def record_export(
        self,
        session: Any,
        *,
        actor: str,
        reason: str,
        request_id: str | None,
        at: datetime,
        detail: dict[str, Any],
    ) -> None:
        """Append an ``audit.export`` row in the caller's transaction."""
