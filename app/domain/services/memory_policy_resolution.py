"""The one place a memory policy is resolved for any owner (MEM-007, MEM-008)."""

from __future__ import annotations

import uuid

from app.domain.interfaces.privacy import IPrivacyPreferenceRepository
from app.domain.models.privacy import MemoryPrivacyPolicy


async def resolve_memory_policy(
    repo: IPrivacyPreferenceRepository, user_id: uuid.UUID, *, is_guest: bool = False
) -> MemoryPrivacyPolicy:
    """Guests are always off; else the owner's choice, then its parent's, then the default."""
    if is_guest:
        return MemoryPrivacyPolicy.guest()
    own = await repo.get_stored_policy(user_id)
    if own is not None:
        return own
    parent_id = await repo.get_consent_parent(user_id)
    inherited = await repo.get_stored_policy(parent_id) if parent_id else None
    return inherited or MemoryPrivacyPolicy.member_default()
