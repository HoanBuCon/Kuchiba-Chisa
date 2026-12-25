"""Records which owner a Discord Private channel inherits memory consent from (MEM-008)."""

from __future__ import annotations

from app.application.privacy.memory_policy import MemoryPolicyService
from app.application.security.memory_subject import (
    guild_memory_subject_uuid,
    memory_subject_uuid,
)
from app.domain.interfaces.session import IDbSession
from app.domain.value_objects.principal import PrincipalContext


async def record_consent_parent(
    principal: PrincipalContext, session: IDbSession, memory_policy: MemoryPolicyService
) -> None:
    """Every request that acts for an owner calls this before the owner stores anything."""
    if principal.memory_scope is None:
        return
    await memory_policy.link_consent_parent(
        session, memory_subject_uuid(principal), guild_memory_subject_uuid(principal)
    )
