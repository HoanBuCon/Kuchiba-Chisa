"""Masks, guards and annotates a request before anything reaches a provider or storage."""

from __future__ import annotations

import logging
from dataclasses import replace

from app.application.turns.contracts import TurnRequest
from app.application.turns.events import STATUS_INPUT_BLOCKED, STATUS_MEMORY_CONSENT_REQUIRED
from app.domain.interfaces.explicit_memory import IExplicitMemoryWriter, RememberOutcome
from app.domain.interfaces.image_describer import IImageDescriber, ImageDescriptionError
from app.domain.interfaces.llm_provider import LLMCallBudget, LLMError
from app.domain.models.thread import Thread
from app.domain.services.chisa_voice import INPUT_BLOCKED, MEMORY_CONSENT_REQUIRED
from app.domain.services.guardrails.injection_guard import (
    ContentSource,
    GuardAction,
    InjectionGuard,
)
from app.domain.services.guardrails.pii_redaction import PiiRedactor
from app.domain.services.knowledge.composer import ComposedAnswer
from app.domain.services.knowledge.turn_budget import Extension, request_extension
from app.domain.services.remember_intent import remember_request

log = logging.getLogger(__name__)
IMAGE_UNREADABLE_NOTE = "The user attached an image, but it could not be read; say so honestly."


class TurnPreparer:
    def __init__(
        self,
        injection_guard: InjectionGuard,
        pii: PiiRedactor,
        explicit_memory: IExplicitMemoryWriter | None,
        image_describer: IImageDescriber | None,
    ) -> None:
        self._injection_guard = injection_guard
        self._pii = pii
        self._explicit_memory = explicit_memory
        self._image_describer = image_describer

    async def prepare(
        self, request: TurnRequest, thread: Thread, budget: LLMCallBudget
    ) -> tuple[TurnRequest, ComposedAnswer | None]:
        """The masked, guarded request, or the refusal that replaces the turn."""
        # Everything below reaches providers or storage, so it sees only the masked text.
        request = replace(request, message=self._pii.redact(request.message).value)
        assessment = self._injection_guard.assess(request.message, ContentSource.USER)
        if assessment.action is GuardAction.BLOCK:
            blocked = ComposedAnswer(INPUT_BLOCKED, abstained=True, status=STATUS_INPUT_BLOCKED)
            return request, blocked
        if await self._unable_to_remember(request, thread):
            declined = ComposedAnswer(
                MEMORY_CONSENT_REQUIRED, abstained=True, status=STATUS_MEMORY_CONSENT_REQUIRED
            )
            return request, declined
        return self._referenced(await self._attached(request, budget)), None

    def _referenced(self, request: TurnRequest) -> TurnRequest:
        """Masks the replied-to text like the message and drops it when it looks like an attack."""
        reference = request.reference
        if reference is None:
            return request
        author = " ".join(self._pii.redact(reference.author).value.split())
        content = " ".join(self._pii.redact(reference.content).value.split())
        verdict = self._injection_guard.assess(content, ContentSource.WEB)
        if verdict.action is not GuardAction.ALLOW:
            content = ""
        note = f'{author}: "{content}"' if content else author
        return replace(request, reference=None, reference_note=note)

    async def _attached(self, request: TurnRequest, budget: LLMCallBudget) -> TurnRequest:
        """Images become fenced per-turn notes; a failure degrades the turn, never fails it."""
        if not request.images:
            return request
        note = IMAGE_UNREADABLE_NOTE
        # Without its own call the vision step would spend the Composer's (ADV-009).
        if self._image_describer is not None and request_extension(budget, Extension.VISION):
            try:
                described = await self._image_describer.describe(request.images, budget)
            except (ImageDescriptionError, LLMError):
                log.warning("Image description failed", exc_info=True)
            else:
                safe = self._pii.redact(described).value
                verdict = self._injection_guard.assess(safe, ContentSource.IMAGE_DERIVED)
                if verdict.action is GuardAction.ALLOW:
                    note = safe
        return replace(request, images=(), attachment_notes=(note,))

    async def _unable_to_remember(self, request: TurnRequest, thread: Thread) -> bool:
        """Writes an explicit "remember this" now (MEM-006); True when consent is missing."""
        content = remember_request(request.message)
        if content is None or self._explicit_memory is None:
            return False
        if request.is_guest:
            return True
        try:
            outcome = await self._explicit_memory.remember(
                request.owner, str(thread.id), content, str(request.turn_id)
            )
        except Exception:  # noqa: BLE001 - a failed write must not cost the person their answer
            log.warning("Explicit memory write failed", exc_info=True)
            return False
        return outcome is RememberOutcome.NO_CONSENT
