"""Threads and their turn history."""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, ConfigDict, Field

from app.application.dependencies import get_chat_turn_runtime, get_entity_image_service
from app.application.entity_images import EntityImageService
from app.domain.models.thread import ChatMode, TurnRecord
from app.domain.services.guardrails.pii_redaction import PiiRedactor
from app.interface.api.dependencies.feature_flags import require_chat_v2
from app.interface.api.routes.v2.common import (
    TAG,
    ThreadView,
    Writer,
    owner_of,
    require_member,
    thread_not_found,
    thread_view,
)

router = APIRouter(tags=[TAG])
MAX_TITLE_CHARS = 255
THREAD_LIST_LIMIT = 50
THREAD_TURNS_LIMIT = 50
PII_REDACTOR = PiiRedactor()


class ThreadCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: ChatMode = ChatMode.ADVANCED


class ThreadPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=MAX_TITLE_CHARS)
    mode: ChatMode | None = None


class TurnView(BaseModel):
    turn_id: UUID
    question: str
    answer: str
    lane: str
    status: str
    citations: list[dict[str, Any]]


def _turn_view(turn: TurnRecord) -> TurnView:
    return TurnView(
        turn_id=turn.turn_id,
        question=turn.question,
        answer=turn.answer,
        lane=turn.lane,
        status=turn.status,
        citations=list(turn.citations),
    )


@router.get("/threads", dependencies=[Depends(require_chat_v2)])
async def list_threads(principal: Writer) -> list[ThreadView]:
    runtime = await get_chat_turn_runtime()
    threads = await runtime.threads.list_for(owner_of(principal), THREAD_LIST_LIMIT)
    return [thread_view(thread) for thread in threads]


@router.post(
    "/threads", dependencies=[Depends(require_chat_v2)], status_code=status.HTTP_201_CREATED
)
async def create_thread(body: ThreadCreate, principal: Writer) -> ThreadView:
    require_member(principal)
    runtime = await get_chat_turn_runtime()
    return thread_view(
        await runtime.threads.create(owner_of(principal), principal.source, body.mode)
    )


@router.get("/threads/{thread_id}/turns", dependencies=[Depends(require_chat_v2)])
async def list_thread_turns(
    thread_id: UUID,
    principal: Writer,
    images: Annotated[EntityImageService, Depends(get_entity_image_service)],
) -> list[TurnView]:
    runtime = await get_chat_turn_runtime()
    # The store reads turns by thread alone, so ownership is settled here first.
    if await runtime.threads.get(thread_id, owner_of(principal)) is None:
        raise thread_not_found()
    turns = await runtime.threads.recent_turns(thread_id, THREAD_TURNS_LIMIT)
    return [_with_fresh_images(_turn_view(turn), images) for turn in turns]


def _with_fresh_images(view: TurnView, images: EntityImageService) -> TurnView:
    """Stored image links are signed and expire, so history gets newly signed ones."""
    citations = [_fresh_image(citation, images) for citation in view.citations]
    return view.model_copy(update={"citations": citations})


def _fresh_image(citation: dict[str, Any], images: EntityImageService) -> dict[str, Any]:
    if not citation.get("image"):
        return citation
    return {**citation, "image": images.for_entity(str(citation.get("title_or_url", "")))}


@router.get("/threads/{thread_id}", dependencies=[Depends(require_chat_v2)])
async def get_thread(thread_id: UUID, principal: Writer) -> ThreadView:
    runtime = await get_chat_turn_runtime()
    thread = await runtime.threads.get(thread_id, owner_of(principal))
    if thread is None:
        raise thread_not_found()
    return thread_view(thread)


@router.patch("/threads/{thread_id}", dependencies=[Depends(require_chat_v2)])
async def patch_thread(thread_id: UUID, body: ThreadPatch, principal: Writer) -> ThreadView:
    runtime = await get_chat_turn_runtime()
    # Clients title a thread from its first message, which turns only ever store masked.
    title = PII_REDACTOR.redact(body.title).value if body.title else None
    thread = await runtime.threads.update(
        thread_id, owner_of(principal), title=title, mode=body.mode
    )
    if thread is None:
        raise thread_not_found()
    # Leaving Agentic drops the question it was waiting on (MODE-005).
    if body.mode is not None and body.mode is not ChatMode.AGENTIC:
        await runtime.turns.cancel_interrupt(thread_id)
    return thread_view(thread)


@router.delete(
    "/threads/{thread_id}",
    dependencies=[Depends(require_chat_v2)],
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_thread(thread_id: UUID, principal: Writer) -> None:
    runtime = await get_chat_turn_runtime()
    if not await runtime.threads.delete(thread_id, owner_of(principal)):
        raise thread_not_found()
