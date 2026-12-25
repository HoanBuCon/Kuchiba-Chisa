"""`POST /api/v2/chat/turns`: one streamed chat turn (section 8.1)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.application.chat_turns import (
    EVENT_COMPLETED,
    EVENT_FAILED,
    EVENT_TOKEN,
    ReplyReference,
    ThreadBusyError,
    ThreadNotFoundError,
    TurnRequest,
)
from app.application.dependencies import get_chat_turn_runtime
from app.application.security.chat_admission import ChatAdmissionControl, QuotaReservation
from app.application.security.input_limits import InputLimitError, InputLimitPolicy
from app.config.settings import settings
from app.domain.interfaces.llm_provider import LLMError
from app.domain.models.community_context import CommunityLine, CommunityRequest
from app.domain.models.rbac import Permission
from app.domain.models.thread import ChatMode
from app.domain.services.chisa_voice import TURN_BUSY, TURN_FAILED
from app.domain.value_objects.principal import PrincipalContext
from app.infrastructure.logging.logger import get_logger
from app.interface.api.dependencies.chat_admission import Admission, admit_chat
from app.interface.api.dependencies.errors import access_denied
from app.interface.api.dependencies.feature_flags import require_chat_v2
from app.interface.api.dependencies.human_check import HumanCheck, enforce_human_check
from app.interface.api.routes.v2.common import (
    ANONYMOUS_AUTHENTICATION,
    TAG,
    WORKLOAD_KIND,
    Chatter,
    Writer,
    bot_thread,
    channel_ceiling,
    owner_of,
    thread_not_found,
)
from app.interface.api.sse import with_heartbeat
from app.interface.middlewares.observability import mark_stream_first_token

router = APIRouter(tags=[TAG])
log = get_logger(__name__)
COMMUNITY_SCOPE = "community:write"
CODE_INTERNAL_ERROR = "internal_error"
MAX_MESSAGE_CHARS = 4000
MAX_REFERENCE_AUTHOR_CHARS = 64
MAX_REFERENCE_CONTENT_CHARS = 500
STREAM_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}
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
    # Sent by v1-style clients for images of a replied-to message; accepted, not read by v2.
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


class _QuotaCharge:
    """One quota reservation that is refunded at most once, and never once the turn is stored."""

    def __init__(
        self, admission: ChatAdmissionControl, reservation: QuotaReservation | None
    ) -> None:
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
        raise access_denied()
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


def _sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


async def _require_human_for_guest_first_turn(
    body: TurnBody, http_request: Request, principal: Writer, check: HumanCheck
) -> None:
    """A guest proves it is human once per thread; later turns ride the same thread."""
    if not check.enforced or principal.authentication != ANONYMOUS_AUTHENTICATION:
        return
    if body.thread_id is not None:
        runtime = await get_chat_turn_runtime()
        owned = await runtime.threads.get(body.thread_id, owner_of(principal)) is not None
        if owned and await runtime.threads.recent_turns(body.thread_id, 1):
            return
    await enforce_human_check(http_request, check)


@router.post(
    "/chat/turns",
    dependencies=[Depends(require_chat_v2), Depends(_require_human_for_guest_first_turn)],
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
        and await runtime.threads.get(body.thread_id, owner_of(principal)) is None
    ):
        raise thread_not_found()
    reservation = await admit_chat(admission, principal, http_request)
    request = TurnRequest(
        owner=owner_of(principal),
        channel=principal.source,
        message=body.message,
        turn_id=body.turn_id,
        thread_id=body.thread_id,
        mode_override=body.mode_override,
        can_use_agentic=Permission.CHAT_AGENTIC in permissions,
        channel_ceiling=await channel_ceiling(runtime, principal),
        is_guest=principal.authentication == ANONYMOUS_AUTHENTICATION,
        channel_thread_id=bot_thread(principal),
        images=tuple(body.images or ()),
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
