"""Identity, ownership and views shared by the `/api/v2` chat routers."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.dependencies import ChatTurnRuntime, get_memory_policy_service
from app.application.privacy.consent_parent import record_consent_parent
from app.application.privacy.memory_policy import MemoryPolicyService
from app.application.security.memory_subject import memory_subject
from app.domain.models.rbac import Permission
from app.domain.models.thread import ChatMode, Thread, channel_thread_id
from app.domain.value_objects.principal import PrincipalContext
from app.infrastructure.database.engine import get_db_session
from app.interface.api.dependencies.chat_admission import Admission, deny_workload_account_target
from app.interface.api.dependencies.security import require_permission, require_scope

TAG = "Chat v2"
Chatter = Annotated[frozenset[Permission], Depends(require_permission(Permission.CHAT_WRITE))]
ACCOUNT_AUTHENTICATION = "account"
ANONYMOUS_AUTHENTICATION = "anonymous"
WORKLOAD_KIND = "workload"


class ThreadView(BaseModel):
    id: UUID
    channel: str
    mode: ChatMode
    title: str | None


def thread_view(thread: Thread) -> ThreadView:
    return ThreadView(id=thread.id, channel=thread.channel, mode=thread.mode, title=thread.title)


def owner_of(principal: PrincipalContext) -> str:
    """The same identity erasure and consent use, so they reach everything stored here."""
    return memory_subject(principal)


def bot_thread(principal: PrincipalContext) -> UUID | None:
    if principal.kind != WORKLOAD_KIND or not principal.channel_id:
        return None
    return channel_thread_id(owner_of(principal), principal.tenant_id, principal.channel_id)


async def channel_ceiling(runtime: ChatTurnRuntime, principal: PrincipalContext) -> ChatMode | None:
    """Only a guild channel can carry a ceiling; DMs and web callers have none (MODE-009)."""
    if principal.kind != WORKLOAD_KIND or not principal.tenant_id or not principal.channel_id:
        return None
    return await runtime.channel_ceilings.get(principal.tenant_id, principal.channel_id)


async def owner_principal(
    principal: Annotated[PrincipalContext, Depends(require_scope("chat:write"))],
    admission: Admission,
    # Function scope closes the session before a stream starts, so no connection is held open.
    session: Annotated[AsyncSession, Depends(get_db_session, scope="function")],
    memory_policy: Annotated[MemoryPolicyService, Depends(get_memory_policy_service)],
) -> PrincipalContext:
    """A Discord workload credential never acts for a registered web account (IAM-009)."""
    await deny_workload_account_target(admission, session, principal, principal.subject_id)
    await record_consent_parent(principal, session, memory_policy)
    return principal


# Every route that acts for an owner takes this one, so the boundary cannot be skipped per route.
Writer = Annotated[PrincipalContext, Depends(owner_principal)]


def is_member(principal: PrincipalContext) -> bool:
    return principal.authentication == ACCOUNT_AUTHENTICATION


def account_required() -> HTTPException:
    return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account required")


def require_member(principal: PrincipalContext) -> None:
    """Guests have no long-term memory, so they have no memory to manage (MEM-007)."""
    if not is_member(principal):
        raise account_required()


def thread_not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Thread not found")
