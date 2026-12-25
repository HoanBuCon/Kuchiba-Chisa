"""What Chisa remembers about the caller: channel erasure, core memory, items and facts."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.dependencies import (
    get_chat_turn_runtime,
    get_clear_user_memory_use_case,
    get_manage_personal_memory_use_case,
    get_memory_policy_service,
)
from app.application.privacy.memory_policy import MemoryPolicyService
from app.application.security.memory_subject import memory_subject_uuid
from app.application.usecases.clear_user_memory import ClearUserMemoryUseCase
from app.application.usecases.manage_personal_memory import ManagePersonalMemoryUseCase
from app.domain.interfaces.memory_text_store import StoredMemory
from app.domain.services.core_memory import CoreMemory
from app.domain.value_objects.principal import PrincipalContext
from app.infrastructure.database.engine import get_db_session
from app.interface.api.dependencies.feature_flags import require_chat_v2
from app.interface.api.routes.v2.common import (
    TAG,
    WORKLOAD_KIND,
    Writer,
    owner_of,
    require_member,
    thread_not_found,
)

router = APIRouter(tags=[TAG])
MAX_MEMORY_CHARS = 2000
MEMORY_PAGE_DEFAULT = 20
MEMORY_PAGE_MAX = 100


@router.delete(
    "/me/channel-memory",
    dependencies=[Depends(require_chat_v2)],
    status_code=status.HTTP_204_NO_CONTENT,
    responses={status.HTTP_202_ACCEPTED: {"description": "Erasure is pending retry"}},
)
async def clear_channel_memory(
    principal: Writer,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    clear_use_case: Annotated[ClearUserMemoryUseCase, Depends(get_clear_user_memory_use_case)],
) -> Response:
    """Discord `/clear`: erases everything filed under this (guild, user) or DM, no other scope."""
    if principal.kind != WORKLOAD_KIND:
        raise thread_not_found()
    # The bot keeps the member mapping until erasure completes, so 202 must be recognisable.
    return await _erase_memory(principal, session, clear_use_case)


@router.delete(
    "/me/memory",
    dependencies=[Depends(require_chat_v2)],
    status_code=status.HTTP_204_NO_CONTENT,
    responses={status.HTTP_202_ACCEPTED: {"description": "Erasure is pending retry"}},
)
async def clear_web_memory(
    principal: Writer,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    clear_use_case: Annotated[ClearUserMemoryUseCase, Depends(get_clear_user_memory_use_case)],
) -> Response:
    """Web `/clear`: erases the member's memory and conversations; the account stays (MEM-008)."""
    if principal.kind == WORKLOAD_KIND:
        raise thread_not_found()
    require_member(principal)
    return await _erase_memory(principal, session, clear_use_case)


async def _erase_memory(
    principal: PrincipalContext, session: AsyncSession, clear_use_case: ClearUserMemoryUseCase
) -> Response:
    result = await clear_use_case.execute(session, owner_of(principal))
    if result["status"] != "completed":
        return JSONResponse({"status": "pending_retry"}, status_code=status.HTTP_202_ACCEPTED)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me/memory/core", dependencies=[Depends(require_chat_v2)])
async def get_core_memory(principal: Writer) -> CoreMemory:
    require_member(principal)
    runtime = await get_chat_turn_runtime()
    return CoreMemory.model_validate(await runtime.core_memory.get(owner_of(principal)) or {})


@router.put("/me/memory/core", dependencies=[Depends(require_chat_v2)])
async def put_core_memory(
    body: CoreMemory,
    principal: Writer,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    memory_policy: Annotated[MemoryPolicyService, Depends(get_memory_policy_service)],
) -> CoreMemory:
    require_member(principal)
    policy = await memory_policy.get(
        session, memory_subject_uuid(principal), is_guest=principal.is_guest
    )
    if not policy.allows_long_term_memory:
        # Storing memory needs consent even when the person typed it (MEM-006).
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Memory is turned off")
    runtime = await get_chat_turn_runtime()
    await runtime.core_memory.put(owner_of(principal), body.model_dump())
    return body


@router.delete(
    "/me/memory/core",
    dependencies=[Depends(require_chat_v2)],
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_core_memory(principal: Writer) -> None:
    require_member(principal)
    runtime = await get_chat_turn_runtime()
    await runtime.core_memory.delete(owner_of(principal))


class MemoryItemView(BaseModel):
    id: UUID
    type: str
    content: str
    importance: float
    created_at: datetime


class MemoryItemPage(BaseModel):
    items: list[MemoryItemView]
    limit: int
    offset: int


class MemoryItemPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    content: str = Field(min_length=1, max_length=MAX_MEMORY_CHARS)


class MemoryFactView(BaseModel):
    id: UUID
    subject: str
    predicate: str
    object: str
    valid_from: datetime
    valid_to: datetime | None
    superseded_by: UUID | None
    confidence: float


def _memory_view(memory: StoredMemory) -> MemoryItemView:
    return MemoryItemView(
        id=UUID(memory.memory_id),
        type=memory.memory_type,
        content=memory.content,
        importance=memory.importance_score,
        created_at=datetime.fromtimestamp(memory.created_at, UTC),
    )


def _memory_not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Memory not found")


@router.get("/me/memory/items", dependencies=[Depends(require_chat_v2)])
async def list_memory_items(
    principal: Writer,
    manage: Annotated[ManagePersonalMemoryUseCase, Depends(get_manage_personal_memory_use_case)],
    limit: Annotated[int, Query(ge=1, le=MEMORY_PAGE_MAX)] = MEMORY_PAGE_DEFAULT,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> MemoryItemPage:
    # Guests have no long-term memory (MEM-007), so their list is empty.
    if principal.is_guest:
        return MemoryItemPage(items=[], limit=limit, offset=offset)
    memories = await manage.list_items(owner_of(principal), limit, offset)
    return MemoryItemPage(items=[_memory_view(m) for m in memories], limit=limit, offset=offset)


@router.patch("/me/memory/items/{memory_id}", dependencies=[Depends(require_chat_v2)])
async def edit_memory_item(
    memory_id: UUID,
    body: MemoryItemPatch,
    principal: Writer,
    manage: Annotated[ManagePersonalMemoryUseCase, Depends(get_manage_personal_memory_use_case)],
) -> MemoryItemView:
    memory = None
    if not principal.is_guest:
        memory = await manage.edit_item(owner_of(principal), memory_id, body.content)
    if memory is None:
        raise _memory_not_found()
    return _memory_view(memory)


@router.delete(
    "/me/memory/items/{memory_id}",
    dependencies=[Depends(require_chat_v2)],
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_memory_item(
    memory_id: UUID,
    principal: Writer,
    manage: Annotated[ManagePersonalMemoryUseCase, Depends(get_manage_personal_memory_use_case)],
) -> None:
    if principal.is_guest or not await manage.delete_item(owner_of(principal), memory_id):
        raise _memory_not_found()


@router.delete(
    "/me/memory/items",
    dependencies=[Depends(require_chat_v2)],
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_all_memory_items(
    principal: Writer,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    manage: Annotated[ManagePersonalMemoryUseCase, Depends(get_manage_personal_memory_use_case)],
) -> None:
    if not principal.is_guest:
        await manage.delete_all_items(session, owner_of(principal))


@router.get("/me/memory/facts", dependencies=[Depends(require_chat_v2)])
async def list_memory_facts(
    principal: Writer,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    manage: Annotated[ManagePersonalMemoryUseCase, Depends(get_manage_personal_memory_use_case)],
    history: bool = False,
) -> list[MemoryFactView]:
    facts = []
    if not principal.is_guest:
        facts = await manage.list_facts(session, owner_of(principal), history)
    return [
        MemoryFactView(
            id=fact.fact_id,
            subject=fact.subject,
            predicate=fact.predicate,
            object=fact.object,
            valid_from=fact.valid_from,
            valid_to=fact.valid_to,
            superseded_by=fact.superseded_by,
            confidence=fact.confidence,
        )
        for fact in facts
    ]


@router.delete(
    "/me/memory/facts/{fact_id}",
    dependencies=[Depends(require_chat_v2)],
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_memory_fact(
    fact_id: UUID,
    principal: Writer,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    manage: Annotated[ManagePersonalMemoryUseCase, Depends(get_manage_personal_memory_use_case)],
) -> None:
    owner = owner_of(principal)
    if principal.is_guest or not await manage.delete_fact(session, owner, fact_id):
        raise _memory_not_found()
