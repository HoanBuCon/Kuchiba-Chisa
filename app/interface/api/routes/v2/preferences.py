"""Long-term memory consent and retention of the caller."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.dependencies import get_memory_policy_service
from app.application.privacy.memory_policy import MemoryPolicyService
from app.application.security.memory_subject import memory_subject_uuid
from app.domain.models.privacy import MemoryPrivacyPolicy
from app.infrastructure.database.engine import get_db_session
from app.interface.api.dependencies.feature_flags import require_chat_v2
from app.interface.api.routes.v2.common import TAG, Writer, account_required, is_member

router = APIRouter(tags=[TAG])
DEFAULT_RETENTION_DAYS = 365
MAX_RETENTION_DAYS = 365


class PreferencesPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    memory_enabled: bool | None = None
    retention_days: int | None = Field(default=None, ge=1, le=MAX_RETENTION_DAYS)


class PreferencesView(BaseModel):
    memory_enabled: bool
    retention_days: int | None
    consented_at: str | None


def _preferences_view(policy: MemoryPrivacyPolicy) -> PreferencesView:
    return PreferencesView(
        memory_enabled=policy.long_term_memory_enabled,
        retention_days=policy.retention_days,
        consented_at=policy.consented_at.isoformat() if policy.consented_at else None,
    )


@router.get("/me/preferences", dependencies=[Depends(require_chat_v2)])
async def get_preferences(
    principal: Writer,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    memory_policy: Annotated[MemoryPolicyService, Depends(get_memory_policy_service)],
) -> PreferencesView:
    policy = await memory_policy.get(
        session, memory_subject_uuid(principal), is_guest=principal.is_guest
    )
    return _preferences_view(policy)


@router.put("/me/preferences", dependencies=[Depends(require_chat_v2)])
async def update_preferences(
    body: PreferencesPatch,
    principal: Writer,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    memory_policy: Annotated[MemoryPolicyService, Depends(get_memory_policy_service)],
) -> PreferencesView:
    """Turning memory off erases everything derived from it; guests can never turn it on."""
    subject = memory_subject_uuid(principal)
    current = await memory_policy.get(session, subject, is_guest=principal.is_guest)
    enabled = body.memory_enabled
    if enabled is None:
        enabled = current.long_term_memory_enabled
    if enabled and not is_member(principal):
        raise account_required()
    retention = body.retention_days or current.retention_days or DEFAULT_RETENTION_DAYS
    policy = await memory_policy.update(
        session, subject, enabled=enabled, retention_days=retention if enabled else None
    )
    await session.commit()
    return _preferences_view(policy)
