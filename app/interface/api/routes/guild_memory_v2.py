"""Discord admin `/clear` over v2: erases only the guild in the token (IAM-009)."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.dependencies import (
    get_chat_admission_control,
    get_clear_community_memory_use_case,
    get_clear_guild_memory_use_case,
)
from app.application.security.authorization import AuthorizationError, AuthorizationPolicy
from app.application.security.memory_subject import memory_subject
from app.application.usecases.clear_guild_memory import GuildClearMode
from app.config.settings import settings
from app.domain.value_objects.principal import PrincipalContext
from app.infrastructure.database.engine import get_db_session
from app.interface.api.dependencies.chat_admission import deny_workload_account_target
from app.interface.api.dependencies.security import CurrentPrincipal

router = APIRouter(prefix="/guilds/me", tags=["Guild memory"])

# The scopes v1 already requires; the bot signs them only after it checked Discord permissions.
COMMUNITY_ADMIN_SCOPE = "community:clear:any"
PRIVATE_ADMIN_SCOPE = "chat:clear:any"
COMMUNITY_SELF_SCOPE = "community:clear:self"
DM_TENANT = "DM"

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


def _outcome(completed: bool, **counts: int) -> JSONResponse:
    code = status.HTTP_200_OK if completed else status.HTTP_202_ACCEPTED
    return JSONResponse(
        status_code=code,
        content={"status": "ok" if completed else "pending_retry", **counts},
    )


@router.delete(
    "/memory",
    dependencies=[Depends(_enabled)],
    responses={status.HTTP_202_ACCEPTED: {"description": "Some erasure is pending retry"}},
)
async def clear_guild_memory(
    principal: CurrentPrincipal,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    clear_use_case: Annotated[Any, Depends(get_clear_guild_memory_use_case)],
    admission: Annotated[Any, Depends(get_chat_admission_control)],
    mode: Annotated[Literal["community", "private", "all"], Query()],
) -> JSONResponse:
    """Admin `/clear scope:all`: erases the token's guild only, idempotently."""
    clear_mode = GuildClearMode(mode)
    try:
        guild_id = _require_discord_bot(principal)
        for scope in _MODE_SCOPES[clear_mode]:
            AuthorizationPolicy.require_scope(principal, scope)
    except AuthorizationError as error:
        raise _denied() from error

    async def member_allowed(discord_user_id: str) -> bool:
        try:
            await deny_workload_account_target(admission, session, principal, discord_user_id)
        except HTTPException:
            return False
        return True

    result = await clear_use_case.execute(session, guild_id, clear_mode, member_allowed)
    return _outcome(
        result.completed,
        members=result.members_total,
        members_pending=result.members_pending,
        members_skipped=result.members_skipped,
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
