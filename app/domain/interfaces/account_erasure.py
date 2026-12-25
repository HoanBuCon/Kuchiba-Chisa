"""Port for removing what only an account owns, after its memory is gone (P-1, P-3)."""

from __future__ import annotations

from typing import Protocol
from uuid import UUID


class AdminAccountErasureError(RuntimeError):
    """The admin role is revoked on the server before the account can go (SEC-ADM-001)."""


class IAccountErasure(Protocol):
    async def holds_admin_role(self, account_id: UUID) -> bool: ...

    async def export_ids(self, account_id: UUID) -> list[UUID]:
        """Data exports of this account, each naming a file kept outside Postgres."""
        ...

    async def erase_records(self, account_id: UUID, owner: str) -> None:
        """Runs in the caller's transaction and deletes the account row last (SEC-DATA-002)."""
        ...
