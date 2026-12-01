"""Read-only answer to the bot's `/whoami`: link state and mode ceiling (IAM-009, MODE-009)."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from app.domain.models.rbac import Permission
from app.domain.value_objects.principal import PrincipalContext
from app.interface.api.dependencies.security import (
    AuthzServiceDep,
    CurrentPrincipal,
    DbSession,
    require_scope,
)

router = APIRouter(tags=["Discord identity"])
WORKLOAD_AUTHENTICATION = "workload"
WorkloadCaller = Annotated[PrincipalContext, Depends(require_scope("chat:write"))]


class DiscordLinkStatus(BaseModel):
    """Deliberately carries no account id, email or role name."""

    linked: bool
    mode_ceiling: Literal["advanced", "agentic"]


@router.get("/me/discord-link", response_model=DiscordLinkStatus)
async def discord_link_status(
    principal: CurrentPrincipal,
    _scope: WorkloadCaller,
    service: AuthzServiceDep,
    session: DbSession,
) -> DiscordLinkStatus:
    if principal.authentication != WORKLOAD_AUTHENTICATION:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    identity = await service.discord_identity(session, principal.subject_id)
    can_use_agentic = Permission.CHAT_AGENTIC in identity.permissions
    return DiscordLinkStatus(
        linked=identity.linked, mode_ceiling="agentic" if can_use_agentic else "advanced"
    )
