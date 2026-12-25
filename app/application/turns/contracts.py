"""What a chat turn takes in, emits and depends on."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol
from uuid import UUID

from app.domain.entities.emotion import EmotionState
from app.domain.interfaces.llm_provider import LLMCallBudget
from app.domain.models.community_context import CommunityPrompt, CommunityRequest
from app.domain.models.evidence import Evidence
from app.domain.models.thread import ChatMode
from app.domain.services.knowledge.advanced_retrieval import AdvancedEvidence
from app.domain.services.knowledge.composer import ComposedAnswer
from app.domain.services.knowledge.web_context import WebSource


class ThreadBusyError(RuntimeError):
    """Another turn is still running in this thread (MODE-005)."""


class ThreadNotFoundError(LookupError):
    """The thread is missing or belongs to someone else; the two are not told apart."""


@dataclass(frozen=True)
class ReplyReference:
    """Another person's message the user replied to; transient, so never stored (SEC-DATA-002)."""

    author: str
    content: str = ""


@dataclass(frozen=True)
class TurnRequest:
    owner: str
    channel: str
    message: str
    turn_id: UUID
    thread_id: UUID | None = None
    mode_override: ChatMode | None = None
    can_use_agentic: bool = False
    # Set by a guild admin for the channel; it can only lower the mode (MODE-009).
    channel_ceiling: ChatMode | None = None
    is_guest: bool = True
    # Set for bots, which keep no thread id: the same channel always means the same thread.
    channel_thread_id: UUID | None = None
    # Untrusted attachments live for this turn only; nothing below stores them (MON-013).
    images: tuple[str, ...] = ()
    # Accepted for v1 parity: v2 never persists an image, so a reference is always transient.
    is_ephemeral_reference: bool = False
    # Fenced description of the images; kept out of `message`, so it is never stored or remembered.
    attachment_notes: tuple[str, ...] = ()
    # The replied-to message and its masked form for the Composer; neither is ever stored.
    reference: ReplyReference | None = None
    reference_note: str | None = None
    # Set only for a guild channel in community mode, from a verified workload (CONV-005).
    community: CommunityRequest | None = None


@dataclass(frozen=True)
class TurnEvent:
    type: str
    data: dict[str, Any]


class IEvidenceFlow(Protocol):
    async def retrieve(
        self,
        question: str,
        budget: LLMCallBudget | None = None,
        *,
        english: str | None = None,
        subqueries: Sequence[str] = (),
    ) -> AdvancedEvidence: ...


class IAnswerComposer(Protocol):
    async def compose_companion(
        self,
        question: str,
        *,
        emotion: EmotionState,
        history: list[dict[str, str]],
        memories: list[str],
        summary: str | None,
        budget: LLMCallBudget,
        web: Sequence[str] = (),
        attachments: Sequence[str] = (),
        reference: str | None = None,
        community: CommunityPrompt | None = None,
    ) -> ComposedAnswer: ...

    def compose_list(self, listed: Sequence[Evidence]) -> ComposedAnswer: ...

    async def compose(
        self,
        question: str,
        evidence: Sequence[Evidence],
        *,
        emotion: EmotionState,
        history: list[dict[str, str]],
        memories: list[str],
        summary: str | None,
        budget: LLMCallBudget,
        web: Sequence[str] = (),
        web_sources: Sequence[WebSource] = (),
        attachments: Sequence[str] = (),
        reference: str | None = None,
        community: CommunityPrompt | None = None,
    ) -> ComposedAnswer: ...
