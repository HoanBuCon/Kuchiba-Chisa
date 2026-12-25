"""Applies inherited memory consent before a request reads it (MEM-008)."""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.application.security.memory_subject import (
    guild_memory_subject_uuid,
    memory_subject_uuid,
)
from app.domain.value_objects.principal import PrincipalContext


async def inherit_memory_consent(
    principal: PrincipalContext, session: AsyncSession, memory_policy: Any
) -> None:
    """Only a Private channel inherits; guests stay off whatever is stored (MEM-007)."""
    if principal.memory_scope is None or principal.is_guest:
        return
    await memory_policy.inherit_guild_choice(
        session, memory_subject_uuid(principal), guild_memory_subject_uuid(principal)
    )
    # Consent is read on other sessions, so the mirror must be visible to them now.
    await session.commit()
