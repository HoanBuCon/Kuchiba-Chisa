"""Ports for durable privacy settings and revocation audit records."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Protocol

from app.domain.models.privacy import MemoryPrivacyPolicy


class IPrivacyPreferenceRepository(Protocol):
    async def get_memory_policy(self, user_id: uuid.UUID) -> MemoryPrivacyPolicy:
        """Return the member default (on) when no record exists; guests go through the resolver."""
        ...

    async def set_memory_policy(
        self,
        user_id: uuid.UUID,
        *,
        enabled: bool,
        retention_days: int | None,
        changed_at: datetime,
    ) -> MemoryPrivacyPolicy:
        """Persist a policy transition and append a non-content audit record."""
        ...

    async def has_own_choice(self, user_id: uuid.UUID) -> bool:
        """Whether this owner ever chose; a mirrored opt-out is not a choice."""
        ...

    async def set_inherited_opt_out(self, user_id: uuid.UUID) -> None:
        """Mirror another scope's opt-out onto an owner without a choice; no audit record."""
        ...

    async def clear_inherited_choice(self, user_id: uuid.UUID) -> None:
        """Drop a mirrored opt-out; call only for an owner without a choice."""
        ...
