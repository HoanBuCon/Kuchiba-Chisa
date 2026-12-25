"""Channel chat mode and the guild channel's mode ceiling (MODE-009)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict

from app.application.dependencies import get_chat_turn_runtime
from app.domain.models.rbac import Permission
from app.domain.models.thread import ChatMode
from app.domain.value_objects.principal import PrincipalContext
from app.interface.api.dependencies.errors import coded_error
from app.interface.api.dependencies.feature_flags import require_chat_v2
from app.interface.api.dependencies.security import require_scope
from app.interface.api.routes.v2.common import (
    TAG,
    WORKLOAD_KIND,
    Chatter,
    ThreadView,
    Writer,
    bot_thread,
    channel_ceiling,
    owner_of,
    thread_not_found,
    thread_view,
)

CHANNEL_ADMIN_SCOPE = "channel:mode:admin"
router = APIRouter(tags=[TAG])
ChannelAdmin = Annotated[PrincipalContext, Depends(require_scope(CHANNEL_ADMIN_SCOPE))]
CODE_NOT_ENTITLED = "mode_not_entitled"
CODE_CAPPED_BY_CHANNEL = "mode_capped_by_channel"


class ChannelModeBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: ChatMode


class ChannelCeilingBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ceiling: ChatMode


class ChannelCeilingView(BaseModel):
    ceiling: ChatMode


@router.put("/me/channel-mode", dependencies=[Depends(require_chat_v2)])
async def set_channel_mode(
    body: ChannelModeBody, principal: Writer, permissions: Chatter
) -> ThreadView:
    """Sets the mode of the caller's thread in this DM or channel (MODE-009)."""
    thread_id = bot_thread(principal)
    if thread_id is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Channel required")
    runtime = await get_chat_turn_runtime()
    if body.mode is ChatMode.AGENTIC:
        if Permission.CHAT_AGENTIC not in permissions:
            raise coded_error(status.HTTP_403_FORBIDDEN, CODE_NOT_ENTITLED)
        if await channel_ceiling(runtime, principal) is ChatMode.ADVANCED:
            raise coded_error(status.HTTP_403_FORBIDDEN, CODE_CAPPED_BY_CHANNEL)
    owner = owner_of(principal)
    await runtime.threads.get_or_create(thread_id, owner, principal.source, ChatMode.ADVANCED)
    thread = await runtime.threads.update(thread_id, owner, title=None, mode=body.mode)
    if thread is None:
        raise thread_not_found()
    if body.mode is not ChatMode.AGENTIC:
        await runtime.turns.cancel_interrupt(thread_id)
    return thread_view(thread)


@router.put("/channels/mode-ceiling", dependencies=[Depends(require_chat_v2)])
async def set_channel_ceiling(
    body: ChannelCeilingBody, principal: ChannelAdmin
) -> ChannelCeilingView:
    """Needs the admin scope, which the bot grants only to a Manage Guild member."""
    if principal.kind != WORKLOAD_KIND or not principal.tenant_id or not principal.channel_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Guild channel required")
    runtime = await get_chat_turn_runtime()
    await runtime.channel_ceilings.put(principal.tenant_id, principal.channel_id, body.ceiling)
    return ChannelCeilingView(ceiling=body.ceiling)
