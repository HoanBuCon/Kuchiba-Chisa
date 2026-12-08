"""Discord admin `/clear` over v2: erases only the guild in the token (IAM-009, REL-004)."""

from __future__ import annotations

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.dependencies import (
    get_clear_community_memory_use_case,
    get_request_guild_clear_use_case,
)
from app.application.security.authorization import AuthorizationError, AuthorizationPolicy
from app.application.security.memory_subject import memory_subject
from app.application.usecases.clear_guild_memory import GuildClearMode
from app.config.settings import settings
from app.domain.value_objects.principal import PrincipalContext
from app.infrastructure.database.engine import get_db_session
from app.interface.api.dependencies.security import CurrentPrincipal

router = APIRouter(prefix="/guilds/me", tags=["Guild memory"])

# The scopes v1 already requires; the bot signs them only after it checked Discord permissions.
COMMUNITY_ADMIN_SCOPE = "community:clear:any"
PRIVATE_ADMIN_SCOPE = "chat:clear:any"
COMMUNITY_SELF_SCOPE = "community:clear:self"
DM_TENANT = "DM"
_ADMIN_SCOPES = (COMMUNITY_ADMIN_SCOPE, PRIVATE_ADMIN_SCOPE)

_MODE_SCOPES = {
    GuildClearMode.COMMUNITY: (COMMUNITY_ADMIN_SCOPE,),
    GuildClearMode.PRIVATE: (PRIVATE_ADMIN_SCOPE,),
    GuildClearMode.ALL: (COMMUNITY_ADMIN_SCOPE, PRIVATE_ADMIN_SCOPE),
}


def _enabled() -> None:
    if not settings.CHAT_V2_ENABLED:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")


def _denied() -> HTTPException:
    return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")


def _require_discord_bot(principal: PrincipalContext) -> str:
    """Returns the guild id from the verified token, never from the request."""
    AuthorizationPolicy.require_source(principal, "discord")
    if principal.kind != "workload":
        raise AuthorizationError("only the Discord bot may erase guild memory")
    guild_id = AuthorizationPolicy.tenant_id_or_deny(principal)
    if guild_id == DM_TENANT:
        raise AuthorizationError("a DM is not a guild")
    return guild_id


def _authorize_admin(principal: PrincipalContext, mode: GuildClearMode) -> str:
    """The token's guild, once the caller holds every scope the mode needs."""
    try:
        guild_id = _require_discord_bot(principal)
        for scope in _MODE_SCOPES[mode]:
            AuthorizationPolicy.require_scope(principal, scope)
    except AuthorizationError as error:
        raise _denied() from error
    return guild_id


def _authorize_any_admin(principal: PrincipalContext) -> str:
    """The token's guild for a caller that holds at least one guild-admin scope."""
    try:
        guild_id = _require_discord_bot(principal)
    except AuthorizationError as error:
        raise _denied() from error
    if not any(principal.has_scope(scope) for scope in _ADMIN_SCOPES):
        raise _denied()
    return guild_id


def _outcome(completed: bool, **counts: int) -> JSONResponse:
    code = status.HTTP_200_OK if completed else status.HTTP_202_ACCEPTED
    return JSONResponse(
        status_code=code,
        content={"status": "ok" if completed else "pending_retry", **counts},
    )


@router.delete(
    "/memory",
    dependencies=[Depends(_enabled)],
    status_code=status.HTTP_202_ACCEPTED,
    responses={status.HTTP_202_ACCEPTED: {"description": "Erasure queued as a durable job"}},
)
async def clear_guild_memory(
    principal: CurrentPrincipal,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    request_use_case: Annotated[Any, Depends(get_request_guild_clear_use_case)],
    mode: Annotated[Literal["community", "private", "all"], Query()],
) -> JSONResponse:
    """Admin `/clear scope:all`: queues the token's guild erasure, or joins the one in flight."""
    clear_mode = GuildClearMode(mode)
    guild_id = _authorize_admin(principal, clear_mode)
    ticket = await request_use_case.execute(session, guild_id, clear_mode.value)
    return JSONResponse(
        status_code=status.HTTP_202_ACCEPTED,
        content={
            "status": "accepted",
            "job_id": str(ticket.job.job_id),
            "mode": ticket.job.mode,
            "already_queued": ticket.already_queued,
        },
    )


@router.get(
    "/memory/jobs/{job_id}",
    dependencies=[Depends(_enabled)],
    responses={status.HTTP_404_NOT_FOUND: {"description": "No such job in this guild"}},
)
async def get_guild_clear_job(
    job_id: uuid.UUID,
    principal: CurrentPrincipal,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    request_use_case: Annotated[Any, Depends(get_request_guild_clear_use_case)],
) -> JSONResponse:
    """Progress of one guild erasure: `running`, `completed` or `failed` (re-run `/clear`)."""
    guild_id = _authorize_any_admin(principal)
    job = await request_use_case.status(session, guild_id, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    _authorize_admin(principal, GuildClearMode(job.mode))
    return JSONResponse(
        content={"job_id": str(job.job_id), "mode": job.mode, "status": job.state.value}
    )


@router.delete(
    "/community-memory",
    dependencies=[Depends(_enabled)],
    responses={status.HTTP_202_ACCEPTED: {"description": "Erasure is pending retry"}},
)
async def clear_own_community_memory(
    principal: CurrentPrincipal,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    community_use_case: Annotated[Any, Depends(get_clear_community_memory_use_case)],
) -> JSONResponse:
    """`/clear mode:community scope:self`: the caller's footprint in the token's guild."""
    try:
        guild_id = _require_discord_bot(principal)
        AuthorizationPolicy.require_scope(principal, COMMUNITY_SELF_SCOPE)
        channel_id = AuthorizationPolicy.channel_id_or_deny(principal)
    except AuthorizationError as error:
        raise _denied() from error

    result = await community_use_case.execute(
        session,
        guild_id,
        scope="self",
        channel_id=channel_id,
        user_id=memory_subject(principal),
    )
    return _outcome(result["status"] == "completed")
