"""Port for server-side Admin sessions (SEC-ADM-003)."""

from __future__ import annotations

import uuid
from abc import ABC, abstractmethod
from datetime import datetime

from app.domain.models.admin_session import AdminSessionRecord


class IAdminSessionRepository(ABC):
    @abstractmethod
    async def create(self, record: AdminSessionRecord) -> None: ...

    @abstractmethod
    async def get_by_token_hash(self, token_hash: str) -> AdminSessionRecord | None: ...

    @abstractmethod
    async def touch(self, session_id: uuid.UUID, now: datetime) -> None:
        """Record activity so the idle timer restarts."""

    @abstractmethod
    async def promote(self, session_id: uuid.UUID, expires_at: datetime) -> None:
        """Turn an enrollment-only session into a full one with the given expiry."""

    @abstractmethod
    async def revoke(self, session_id: uuid.UUID, now: datetime) -> None: ...

    @abstractmethod
    async def revoke_all(self, account_id: uuid.UUID, now: datetime) -> int: ...
