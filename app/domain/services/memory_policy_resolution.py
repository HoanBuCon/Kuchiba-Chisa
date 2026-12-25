"""The one place a memory policy is resolved for a principal that may be a guest (MEM-007)."""

from __future__ import annotations

import uuid

from app.domain.interfaces.privacy import IPrivacyPreferenceRepository
from app.domain.models.privacy import MemoryPrivacyPolicy


async def resolve_memory_policy(
    repo: IPrivacyPreferenceRepository, user_id: uuid.UUID, *, is_guest: bool
) -> MemoryPrivacyPolicy:
    """Guests are always off and never read the store; members get their choice or the default."""
    if is_guest:
        return MemoryPrivacyPolicy.guest()
    return await repo.get_memory_policy(user_id)
