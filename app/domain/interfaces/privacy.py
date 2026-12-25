"""Ports for durable privacy settings and revocation audit records."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Protocol

from app.domain.models.privacy import MemoryPrivacyPolicy


class IPrivacyPreferenceRepository(Protocol):
    async def get_stored_policy(self, user_id: uuid.UUID) -> MemoryPrivacyPolicy | None:
        """The owner's own choice, or None; readers go through `resolve_memory_policy`."""
        ...

    async def get_consent_parent(self, user_id: uuid.UUID) -> uuid.UUID | None:
        """The owner whose choice applies while this one has none."""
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
