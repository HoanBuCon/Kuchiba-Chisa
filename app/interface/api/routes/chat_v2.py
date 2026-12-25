"""`/api/v2` chat turns and threads, behind CHAT_V2_ENABLED while v1 keeps running (section 8.1)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, status
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.chat_turns import (
    EVENT_COMPLETED,
    EVENT_FAILED,
    EVENT_TOKEN,
    ReplyReference,
    ThreadBusyError,
    ThreadNotFoundError,
    TurnRequest,
)
from app.application.dependencies import (
    get_chat_turn_runtime,
    get_clear_user_memory_use_case,
    get_entity_image_service,
    get_manage_personal_memory_use_case,
    get_memory_policy_service,
    get_uploaded_image_service,
)
from app.application.entity_images import EntityImageService, InvalidImageLinkError
from app.application.security.input_limits import InputLimitError, InputLimitPolicy
from app.application.security.memory_subject import memory_subject, memory_subject_uuid
from app.application.uploaded_images import UploadedImageService
from app.config.settings import settings
from app.domain.interfaces.llm_provider import LLMError
from app.domain.interfaces.memory_text_store import StoredMemory
from app.domain.models.community_context import CommunityLine, CommunityRequest
from app.domain.models.rbac import Permission
from app.domain.models.thread import ChatMode, Thread, TurnRecord, channel_thread_id
from app.domain.services.chisa_voice import TURN_BUSY, TURN_FAILED
from app.domain.services.core_memory import CoreMemory
from app.domain.services.guardrails.pii_redaction import PiiRedactor
from app.domain.value_objects.principal import PrincipalContext
from app.infrastructure.database.engine import get_db_session
from app.infrastructure.logging.logger import get_logger
from app.interface.api.dependencies.chat_admission import (
    Admission,
    admit_chat,
    deny_workload_account_target,
)
from app.interface.api.dependencies.human_check import HumanCheck, enforce_human_check
from app.interface.api.dependencies.security import require_permission, require_scope
from app.interface.api.sse import with_heartbeat
from app.interface.middlewares.observability import mark_stream_first_token

CHANNEL_ADMIN_SCOPE = "channel:mode:admin"
COMMUNITY_SCOPE = "community:write"
router = APIRouter(tags=["Chat v2"])
log = get_logger(__name__)
ChannelAdmin = Annotated[PrincipalContext, Depends(require_scope(CHANNEL_ADMIN_SCOPE))]
Chatter = Annotated[frozenset[Permission], Depends(require_permission(Permission.CHAT_WRITE))]
CODE_INTERNAL_ERROR = "internal_error"
CODE_NOT_ENTITLED = "mode_not_entitled"
CODE_CAPPED_BY_CHANNEL = "mode_capped_by_channel"
MAX_MESSAGE_CHARS = 4000
MAX_REFERENCE_AUTHOR_CHARS = 64
MAX_REFERENCE_CONTENT_CHARS = 500
SHA256_PATTERN = r"^[0-9a-f]{64}$"
MAX_TITLE_CHARS = 255
THREAD_LIST_LIMIT = 50
THREAD_TURNS_LIMIT = 50
MAX_MEMORY_CHARS = 2000
DEFAULT_RETENTION_DAYS = 365
MAX_RETENTION_DAYS = 365
MEMORY_PAGE_DEFAULT = 20
MEMORY_PAGE_MAX = 100
STREAM_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}
ACCOUNT_AUTHENTICATION = "account"
ANONYMOUS_AUTHENTICATION = "anonymous"
WORKLOAD_KIND = "workload"
PII_REDACTOR = PiiRedactor()
# The service stores a turn before it streams the first token, so either event proves storage.
STORED_EVENTS = frozenset({EVENT_TOKEN, EVENT_COMPLETED})


class CommunityLineBody(BaseModel):
    """One channel message the bot saw; content is untrusted and never carries identity."""

    model_config = ConfigDict(extra="forbid")

    speaker_name: str = Field(max_length=settings.COMMUNITY_MAX_IDENTIFIER_CHARS)
    content: str = Field(max_length=settings.COMMUNITY_MAX_MESSAGE_CHARS)
    is_bot: bool = False
    created_at: str | None = Field(default=None, max_length=settings.COMMUNITY_MAX_TIMESTAMP_CHARS)
    reply_to_speaker: str | None = Field(
        default=None, max_length=settings.COMMUNITY_MAX_IDENTIFIER_CHARS
    )


class CommunityBody(BaseModel):
    """Guild channel context from the Discord bot; guild, channel and speaker come from the JWT."""

    model_config = ConfigDict(extra="forbid")

    channel_name: str | None = Field(
        default=None, max_length=settings.COMMUNITY_MAX_IDENTIFIER_CHARS
    )
    guild_name: str | None = Field(default=None, max_length=settings.COMMUNITY_MAX_IDENTIFIER_CHARS)
    recent_messages: list[CommunityLineBody] = Field(
        default_factory=list, max_length=settings.COMMUNITY_MAX_HISTORY_MESSAGES
    )


class ReplyReferenceBody(BaseModel):
    """The message replied to: another person's text, read for this turn only (SEC-DATA-002)."""

    model_config = ConfigDict(extra="forbid")

    author: str = Field(min_length=1, max_length=MAX_REFERENCE_AUTHOR_CHARS)
    content: str = Field(default="", max_length=MAX_REFERENCE_CONTENT_CHARS)


class TurnBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=MAX_MESSAGE_CHARS)
    turn_id: UUID
    thread_id: UUID | None = None
    mode_override: ChatMode | None = None
    # HTTP(S) URLs or base64 images; read for this turn only and never stored (CH-001).
    images: list[str] | None = Field(default=None, max_length=settings.VISION_MAX_IMAGES)
    # True when the images come from a message the user replied to; kept for v1 parity.
    is_ephemeral_reference: bool = False

    @field_validator("images")
    @classmethod
    def _images_within_limits(cls, images: list[str] | None) -> list[str] | None:
        try:
            InputLimitPolicy.validate_images(images)
        except InputLimitError as error:
            raise ValueError(str(error)) from error
        return images

    community: CommunityBody | None = None
    # Never stored or remembered: it only reaches the prompt, fenced as untrusted context.
    reference: ReplyReferenceBody | None = None


class ThreadCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: ChatMode = ChatMode.ADVANCED


class ThreadPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=MAX_TITLE_CHARS)
    mode: ChatMode | None = None


class ChannelModeBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: ChatMode


class ChannelCeilingBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ceiling: ChatMode


class ChannelCeilingView(BaseModel):
    ceiling: ChatMode


class ThreadView(BaseModel):
    id: UUID
    channel: str
    mode: ChatMode
    title: str | None


class TurnView(BaseModel):
    turn_id: UUID
    question: str
    answer: str
    lane: str
    status: str
    citations: list[dict[str, Any]]


class _QuotaCharge:
    """One quota reservation that is refunded at most once, and never once the turn is stored."""

    def __init__(self, admission: Any, reservation: Any) -> None:
        self._admission = admission
        self._reservation = reservation
        self._stored = False
        self._refunded = False

    def keep(self) -> None:
        self._stored = True

    async def refund(self) -> None:
        if self._refunded:
            return
        self._refunded = True
        await self._admission.refund(self._reservation)

    async def refund_unless_kept(self) -> None:
        if self._stored:
            return
        # Shielded so the cancellation that brought us here cannot cut the refund short.
        await asyncio.shield(self.refund())


def _view(thread: Thread) -> ThreadView:
    return ThreadView(id=thread.id, channel=thread.channel, mode=thread.mode, title=thread.title)


def _turn_view(turn: TurnRecord) -> TurnView:
    return TurnView(
        turn_id=turn.turn_id,
        question=turn.question,
        answer=turn.answer,
        lane=turn.lane,
        status=turn.status,
        citations=list(turn.citations),
    )


def _owner(principal: PrincipalContext) -> str:
    """The same identity erasure and consent use, so they reach everything stored here."""
    return memory_subject(principal)


def _bot_thread(principal: PrincipalContext) -> UUID | None:
    if principal.kind != WORKLOAD_KIND or not principal.channel_id:
        return None
    return channel_thread_id(_owner(principal), principal.tenant_id, principal.channel_id)


async def _channel_ceiling(runtime: Any, principal: PrincipalContext) -> ChatMode | None:
    """Only a guild channel can carry a ceiling; DMs and web callers have none (MODE-009)."""
    if principal.kind != WORKLOAD_KIND or not principal.tenant_id or not principal.channel_id:
        return None
    return await runtime.channel_ceilings.get(principal.tenant_id, principal.channel_id)


def _community_request(
    principal: PrincipalContext, body: CommunityBody | None
) -> CommunityRequest | None:
    """Only a verified Discord guild workload may add channel context (CONV-005)."""
    if body is None:
        return None
    allowed = (
        principal.kind == WORKLOAD_KIND
        and principal.source == "discord"
        and principal.has_scope(COMMUNITY_SCOPE)
        and bool(principal.tenant_id)
        and bool(principal.channel_id)
    )
    if not allowed or principal.tenant_id is None or principal.channel_id is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Access denied")
    return CommunityRequest(
        guild_id=principal.tenant_id,
        channel_id=principal.channel_id,
        speaker_name=principal.display_name or "",
        channel_name=body.channel_name,
        guild_name=body.guild_name,
        lines=tuple(
            CommunityLine(
                speaker_name=item.speaker_name,
                content=item.content,
                is_bot=item.is_bot,
                created_at=item.created_at,
                reply_to_speaker=item.reply_to_speaker,
            )
            for item in body.recent_messages
        ),
    )


def _denied(code: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={"code": code})


def _require_member(principal: PrincipalContext) -> None:
    """Guests have no long-term memory, so they have no memory to manage (MEM-007)."""
    if principal.authentication != ACCOUNT_AUTHENTICATION:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account required")


async def _owner_principal(
    principal: Annotated[PrincipalContext, Depends(require_scope("chat:write"))],
    admission: Admission,
    # Function scope closes the session before a stream starts, so no connection is held open.
    session: Annotated[AsyncSession, Depends(get_db_session, scope="function")],
) -> PrincipalContext:
    """A Discord workload credential never acts for a registered web account (IAM-009)."""
    await deny_workload_account_target(admission, session, principal, principal.subject_id)
    return principal


# Every route that acts for an owner takes this one, so the boundary cannot be skipped per route.
Writer = Annotated[PrincipalContext, Depends(_owner_principal)]


def _enabled() -> None:
    if not settings.CHAT_V2_ENABLED:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")


def _not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Thread not found")


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


async def _require_human_for_guest_first_turn(
    body: TurnBody, http_request: Request, principal: Writer, check: HumanCheck
) -> None:
    """A guest proves it is human once per thread; later turns ride the same thread."""
    if not check.enforced or principal.authentication != ANONYMOUS_AUTHENTICATION:
        return
    if body.thread_id is not None:
        runtime = await get_chat_turn_runtime()
        owned = await runtime.threads.get(body.thread_id, _owner(principal)) is not None
        if owned and await runtime.threads.recent_turns(body.thread_id, 1):
            return
    await enforce_human_check(http_request, check)


@router.post(
    "/chat/turns",
    dependencies=[Depends(_enabled), Depends(_require_human_for_guest_first_turn)],
)
async def create_turn(
    body: TurnBody,
    http_request: Request,
    principal: Writer,
    admission: Admission,
    permissions: Chatter,
) -> StreamingResponse:
    community = _community_request(principal, body.community)
    runtime = await get_chat_turn_runtime()
    # Ownership is settled before the quota is charged, so a wrong thread id costs nothing.
    if (
        body.thread_id is not None
        and await runtime.threads.get(body.thread_id, _owner(principal)) is None
    ):
        raise _not_found()
    reservation = await admit_chat(admission, principal, http_request)
    request = TurnRequest(
        owner=_owner(principal),
        channel=principal.source,
        message=body.message,
        turn_id=body.turn_id,
        thread_id=body.thread_id,
        mode_override=body.mode_override,
        can_use_agentic=Permission.CHAT_AGENTIC in permissions,
        channel_ceiling=await _channel_ceiling(runtime, principal),
        # Bot users keep the long-term memory they have on v1; consent still decides per person.
        is_guest=principal.authentication == ANONYMOUS_AUTHENTICATION,
        channel_thread_id=_bot_thread(principal),
        images=tuple(body.images or ()),
        is_ephemeral_reference=body.is_ephemeral_reference,
        community=community,
        reference=ReplyReference(body.reference.author, body.reference.content)
        if body.reference
        else None,
    )
    charge = _QuotaCharge(admission, reservation)

    async def events() -> AsyncIterator[str]:
        try:
            async for event in runtime.turns.run(request):
                if event.type in STORED_EVENTS:
                    charge.keep()
                if event.type == EVENT_TOKEN:
                    mark_stream_first_token(http_request.scope)
                if event.type == EVENT_COMPLETED and event.data.get("replayed"):
                    # A replay spends nothing, so it is not charged (REL-003, REL-007).
                    await charge.refund()
                yield _sse(event.type, event.data)
        except (LLMError, ThreadNotFoundError, ThreadBusyError) as error:
            await charge.refund_unless_kept()
            busy = isinstance(error, ThreadBusyError)
            # Only a bounded class name leaves the server; the message is a voice constant.
            yield _sse(
                EVENT_FAILED,
                {"code": type(error).__name__, "message": TURN_BUSY if busy else TURN_FAILED},
            )
        except Exception as error:  # noqa: BLE001 - any failure must still close the stream
            # Anything unexpected still ends the stream cleanly (REL-007).
            log.error("Chat turn stream failed", error_type=type(error).__name__)
            await charge.refund_unless_kept()
            yield _sse(EVENT_FAILED, {"code": CODE_INTERNAL_ERROR, "message": TURN_FAILED})
        except (asyncio.CancelledError, GeneratorExit):
            # The client left; a turn that was never stored gave it nothing to keep (REL-007).
            await charge.refund_unless_kept()
            raise

    return StreamingResponse(
        with_heartbeat(events(), settings.SSE_HEARTBEAT_SECONDS),
        media_type="text/event-stream",
        headers=STREAM_HEADERS,
    )


@router.put("/me/channel-mode", dependencies=[Depends(_enabled)])
async def set_channel_mode(
    body: ChannelModeBody, principal: Writer, permissions: Chatter
) -> ThreadView:
    """Sets the mode of the caller's thread in this DM or channel (MODE-009)."""
    thread_id = _bot_thread(principal)
    if thread_id is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Channel required")
    runtime = await get_chat_turn_runtime()
    if body.mode is ChatMode.AGENTIC:
        if Permission.CHAT_AGENTIC not in permissions:
            raise _denied(CODE_NOT_ENTITLED)
        if await _channel_ceiling(runtime, principal) is ChatMode.ADVANCED:
            raise _denied(CODE_CAPPED_BY_CHANNEL)
    owner = _owner(principal)
    await runtime.threads.get_or_create(thread_id, owner, principal.source, ChatMode.ADVANCED)
    thread = await runtime.threads.update(thread_id, owner, title=None, mode=body.mode)
    if thread is None:
        raise _not_found()
    if body.mode is not ChatMode.AGENTIC:
        await runtime.turns.cancel_interrupt(thread_id)
    return _view(thread)


@router.put("/channels/mode-ceiling", dependencies=[Depends(_enabled)])
async def set_channel_ceiling(
    body: ChannelCeilingBody, principal: ChannelAdmin
) -> ChannelCeilingView:
    """Needs the admin scope, which the bot grants only to a Manage Guild member."""
    if principal.kind != WORKLOAD_KIND or not principal.tenant_id or not principal.channel_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Guild channel required")
    runtime = await get_chat_turn_runtime()
    await runtime.channel_ceilings.put(principal.tenant_id, principal.channel_id, body.ceiling)
    return ChannelCeilingView(ceiling=body.ceiling)


@router.get("/images/{sha256}", dependencies=[Depends(_enabled)])
async def get_entity_image(
    sha256: Annotated[str, Path(pattern=SHA256_PATTERN)],
    expires: int,
    sig: str,
    service: Annotated[EntityImageService, Depends(get_entity_image_service)],
    original: bool = False,
) -> Response:
    """Authorised by the signature alone, because an img tag cannot send a bearer token."""
    try:
        served = await asyncio.to_thread(
            service.serve, sha256, original=original, expires=expires, signature=sig
        )
    except InvalidImageLinkError:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "invalid or expired image link") from None
    except FileNotFoundError:
        raise _not_found() from None
    headers = {"Cache-Control": "private, max-age=300", "X-Content-Type-Options": "nosniff"}
    return Response(served.content, media_type=served.mime, headers=headers)


@router.get("/uploads/{relative_path:path}", dependencies=[Depends(_enabled)])
async def get_uploaded_image(
    relative_path: str,
    expires: int,
    sig: str,
    service: Annotated[UploadedImageService, Depends(get_uploaded_image_service)],
) -> Response:
    """Authorised by the signature alone; the old public /static/uploads mount is gone."""
    try:
        served = await asyncio.to_thread(
            service.serve, relative_path, expires=expires, signature=sig
        )
    except InvalidImageLinkError:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "invalid or expired image link") from None
    except (FileNotFoundError, IsADirectoryError):
        raise _not_found() from None
    headers = {"Cache-Control": "private, max-age=300", "X-Content-Type-Options": "nosniff"}
    return Response(served.content, media_type=served.mime, headers=headers)


@router.get("/threads", dependencies=[Depends(_enabled)])
async def list_threads(principal: Writer) -> list[ThreadView]:
    runtime = await get_chat_turn_runtime()
    threads = await runtime.threads.list_for(_owner(principal), THREAD_LIST_LIMIT)
    return [_view(thread) for thread in threads]


@router.post("/threads", dependencies=[Depends(_enabled)], status_code=status.HTTP_201_CREATED)
async def create_thread(body: ThreadCreate, principal: Writer) -> ThreadView:
    _require_member(principal)
    runtime = await get_chat_turn_runtime()
    return _view(await runtime.threads.create(_owner(principal), principal.source, body.mode))


@router.get("/threads/{thread_id}/turns", dependencies=[Depends(_enabled)])
async def list_thread_turns(
    thread_id: UUID,
    principal: Writer,
    images: Annotated[EntityImageService, Depends(get_entity_image_service)],
) -> list[TurnView]:
    runtime = await get_chat_turn_runtime()
    # The store reads turns by thread alone, so ownership is settled here first.
    if await runtime.threads.get(thread_id, _owner(principal)) is None:
        raise _not_found()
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


@router.get("/threads/{thread_id}", dependencies=[Depends(_enabled)])
async def get_thread(thread_id: UUID, principal: Writer) -> ThreadView:
    runtime = await get_chat_turn_runtime()
    thread = await runtime.threads.get(thread_id, _owner(principal))
    if thread is None:
        raise _not_found()
    return _view(thread)


@router.patch("/threads/{thread_id}", dependencies=[Depends(_enabled)])
async def patch_thread(thread_id: UUID, body: ThreadPatch, principal: Writer) -> ThreadView:
    runtime = await get_chat_turn_runtime()
    # Clients title a thread from its first message, which turns only ever store masked.
    title = PII_REDACTOR.redact(body.title).value if body.title else None
    thread = await runtime.threads.update(thread_id, _owner(principal), title=title, mode=body.mode)
    if thread is None:
        raise _not_found()
    # Leaving Agentic drops the question it was waiting on (MODE-005).
    if body.mode is not None and body.mode is not ChatMode.AGENTIC:
        await runtime.turns.cancel_interrupt(thread_id)
    return _view(thread)


@router.delete(
    "/threads/{thread_id}",
    dependencies=[Depends(_enabled)],
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_thread(thread_id: UUID, principal: Writer) -> None:
    runtime = await get_chat_turn_runtime()
    if not await runtime.threads.delete(thread_id, _owner(principal)):
        raise _not_found()


class PreferencesPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    memory_enabled: bool | None = None
    retention_days: int | None = Field(default=None, ge=1, le=MAX_RETENTION_DAYS)


class PreferencesView(BaseModel):
    memory_enabled: bool
    retention_days: int | None
    consented_at: str | None


def _preferences_view(policy: Any) -> PreferencesView:
    return PreferencesView(
        memory_enabled=policy.long_term_memory_enabled,
        retention_days=policy.retention_days,
        consented_at=policy.consented_at.isoformat() if policy.consented_at else None,
    )


@router.get("/me/preferences", dependencies=[Depends(_enabled)])
async def get_preferences(
    principal: Writer,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    memory_policy: Annotated[Any, Depends(get_memory_policy_service)],
) -> PreferencesView:
    policy = await memory_policy.get(
        session, memory_subject_uuid(principal), is_guest=principal.is_guest
    )
    return _preferences_view(policy)


@router.put("/me/preferences", dependencies=[Depends(_enabled)])
async def update_preferences(
    body: PreferencesPatch,
    principal: Writer,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    memory_policy: Annotated[Any, Depends(get_memory_policy_service)],
) -> PreferencesView:
    """Turning memory off erases everything derived from it; guests can never turn it on."""
    subject = memory_subject_uuid(principal)
    current = await memory_policy.get(session, subject, is_guest=principal.is_guest)
    enabled = body.memory_enabled
    if enabled is None:
        enabled = current.long_term_memory_enabled
    if enabled and not _is_member(principal):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account required")
    retention = body.retention_days or current.retention_days or DEFAULT_RETENTION_DAYS
    policy = await memory_policy.update(
        session, subject, enabled=enabled, retention_days=retention if enabled else None
    )
    await session.commit()
    return _preferences_view(policy)


@router.delete(
    "/me/channel-memory",
    dependencies=[Depends(_enabled)],
    status_code=status.HTTP_204_NO_CONTENT,
    responses={status.HTTP_202_ACCEPTED: {"description": "Erasure is pending retry"}},
)
async def clear_channel_memory(
    principal: Writer,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    clear_use_case: Annotated[Any, Depends(get_clear_user_memory_use_case)],
) -> Response:
    """Discord `/clear`: erases everything filed under this (guild, user) or DM, no other scope."""
    if principal.kind != WORKLOAD_KIND:
        raise _not_found()
    result = await clear_use_case.execute(session, _owner(principal))
    if result["status"] != "completed":
        return Response(status_code=status.HTTP_202_ACCEPTED)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me/memory/core", dependencies=[Depends(_enabled)])
async def get_core_memory(principal: Writer) -> CoreMemory:
    _require_member(principal)
    runtime = await get_chat_turn_runtime()
    return CoreMemory.model_validate(await runtime.core_memory.get(_owner(principal)) or {})


@router.put("/me/memory/core", dependencies=[Depends(_enabled)])
async def put_core_memory(
    body: CoreMemory,
    principal: Writer,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    memory_policy: Annotated[Any, Depends(get_memory_policy_service)],
) -> CoreMemory:
    _require_member(principal)
    policy = await memory_policy.get(
        session, memory_subject_uuid(principal), is_guest=principal.is_guest
    )
    if not policy.allows_long_term_memory:
        # Storing memory needs consent even when the person typed it (MEM-006).
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Memory is turned off")
    runtime = await get_chat_turn_runtime()
    await runtime.core_memory.put(_owner(principal), body.model_dump())
    return body


@router.delete(
    "/me/memory/core",
    dependencies=[Depends(_enabled)],
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_core_memory(principal: Writer) -> None:
    _require_member(principal)
    runtime = await get_chat_turn_runtime()
    await runtime.core_memory.delete(_owner(principal))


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


def _is_member(principal: PrincipalContext) -> bool:
    return principal.authentication == ACCOUNT_AUTHENTICATION


def _memory_not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Memory not found")


@router.get("/me/memory/items", dependencies=[Depends(_enabled)])
async def list_memory_items(
    principal: Writer,
    manage: Annotated[Any, Depends(get_manage_personal_memory_use_case)],
    limit: Annotated[int, Query(ge=1, le=MEMORY_PAGE_MAX)] = MEMORY_PAGE_DEFAULT,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> MemoryItemPage:
    # Guests have no long-term memory (MEM-007), so their list is empty.
    if not _is_member(principal):
        return MemoryItemPage(items=[], limit=limit, offset=offset)
    memories = await manage.list_items(_owner(principal), limit, offset)
    return MemoryItemPage(items=[_memory_view(m) for m in memories], limit=limit, offset=offset)


@router.patch("/me/memory/items/{memory_id}", dependencies=[Depends(_enabled)])
async def edit_memory_item(
    memory_id: UUID,
    body: MemoryItemPatch,
    principal: Writer,
    manage: Annotated[Any, Depends(get_manage_personal_memory_use_case)],
) -> MemoryItemView:
    memory = None
    if _is_member(principal):
        memory = await manage.edit_item(_owner(principal), memory_id, body.content)
    if memory is None:
        raise _memory_not_found()
    return _memory_view(memory)


@router.delete(
    "/me/memory/items/{memory_id}",
    dependencies=[Depends(_enabled)],
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_memory_item(
    memory_id: UUID,
    principal: Writer,
    manage: Annotated[Any, Depends(get_manage_personal_memory_use_case)],
) -> None:
    if not _is_member(principal) or not await manage.delete_item(_owner(principal), memory_id):
        raise _memory_not_found()


@router.delete(
    "/me/memory/items",
    dependencies=[Depends(_enabled)],
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_all_memory_items(
    principal: Writer,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    manage: Annotated[Any, Depends(get_manage_personal_memory_use_case)],
) -> None:
    if _is_member(principal):
        await manage.delete_all_items(session, _owner(principal))


@router.get("/me/memory/facts", dependencies=[Depends(_enabled)])
async def list_memory_facts(
    principal: Writer,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    manage: Annotated[Any, Depends(get_manage_personal_memory_use_case)],
    history: bool = False,
) -> list[MemoryFactView]:
    facts = []
    if _is_member(principal):
        facts = await manage.list_facts(session, _owner(principal), history)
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
    dependencies=[Depends(_enabled)],
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_memory_fact(
    fact_id: UUID,
    principal: Writer,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    manage: Annotated[Any, Depends(get_manage_personal_memory_use_case)],
) -> None:
    owner = _owner(principal)
    if not _is_member(principal) or not await manage.delete_fact(session, owner, fact_id):
        raise _memory_not_found()
