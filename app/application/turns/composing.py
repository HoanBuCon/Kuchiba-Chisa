"""Builds the prompt context of a turn and asks the Composer for the reply (CONV-005)."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from app.application.turns.contracts import IAnswerComposer, TurnRequest
from app.application.turns.conversation import Conversation
from app.application.turns.history import chat_history, exchanges
from app.domain.entities.emotion import EmotionState
from app.domain.interfaces.community_context import ICommunityContext
from app.domain.interfaces.llm_provider import LLMCallBudget
from app.domain.interfaces.observability import IOperationalTelemetry
from app.domain.interfaces.personal_context import PersonalContext
from app.domain.models.community_context import ChannelState, CommunityPrompt
from app.domain.models.evidence import Evidence
from app.domain.observability.steps import StepKind, register_step
from app.domain.services.community.ambient_manager import (
    LEGACY_LEVELS,
    AmbientMoodManager,
    NoticeLevels,
)
from app.domain.services.community.context_block import CommunityContextBuilder
from app.domain.services.knowledge.advanced_retrieval import AdvancedEvidence
from app.domain.services.knowledge.composer import ComposedAnswer
from app.domain.services.knowledge.context_packer import ContextPacker, PackInput
from app.domain.services.knowledge.web_context import WebSource

COMPOSE_STEP = register_step("compose", StepKind.GENERATE)
CONTEXT_PACK_STEP = register_step("context_pack", StepKind.PREPARE)


@dataclass(frozen=True)
class ComposeContext:
    """What the Composer is given besides the question; the Context Packer may shrink it."""

    evidence: Sequence[Evidence]
    history: list[dict[str, str]]
    memories: list[str]
    summary: str | None
    web: Sequence[str]
    attachments: Sequence[str]
    reference: str | None


class TurnComposer:
    def __init__(
        self,
        composer: IAnswerComposer,
        context_packer: ContextPacker | None,
        community_context: ICommunityContext | None,
        community_builder: CommunityContextBuilder,
        ambient_blend_weights: Mapping[str, float] | None,
        telemetry: IOperationalTelemetry,
    ) -> None:
        self._composer = composer
        self._context_packer = context_packer
        self._community = community_context
        self._community_builder = community_builder
        self._ambient_blend_weights = ambient_blend_weights
        self._telemetry = telemetry

    async def companion(
        self,
        request: TurnRequest,
        conversation: Conversation,
        personal: asyncio.Task[PersonalContext],
        budget: LLMCallBudget,
    ) -> ComposedAnswer:
        loaded = await personal
        community, emotion = await self.community_prompt(request, loaded.emotion)
        with self._telemetry.step(COMPOSE_STEP):
            return await self._composer.compose_companion(
                request.message,
                emotion=emotion,
                history=chat_history(exchanges(conversation.history)),
                memories=list(loaded.memories),
                summary=conversation.summary.summary if conversation.summary else None,
                budget=budget,
                attachments=request.attachment_notes,
                reference=request.reference_note,
                community=community,
            )

    async def compose(
        self,
        request: TurnRequest,
        conversation: Conversation,
        found: AdvancedEvidence,
        personal: asyncio.Task[PersonalContext],
        budget: LLMCallBudget,
        recalled: tuple[str, ...] = (),
        web: tuple[str, ...] = (),
        web_sources: tuple[WebSource, ...] = (),
    ) -> ComposedAnswer:
        if found.listed:
            return self._composer.compose_list(found.listed)
        loaded = await personal
        community, emotion = await self.community_prompt(request, loaded.emotion)
        context = ComposeContext(
            evidence=() if found.abstain else found.evidence,
            history=chat_history(exchanges(conversation.history)),
            memories=[*loaded.memories, *recalled],
            summary=conversation.summary.summary if conversation.summary else None,
            web=web,
            attachments=request.attachment_notes,
            reference=request.reference_note,
        )
        if self._context_packer is not None and context.evidence:
            context = await self._packed(found, context)
        with self._telemetry.step(COMPOSE_STEP):
            return await self._composer.compose(
                request.message,
                context.evidence,
                emotion=emotion,
                history=context.history,
                memories=context.memories,
                summary=context.summary,
                budget=budget,
                web=context.web,
                web_sources=web_sources,
                attachments=context.attachments,
                reference=context.reference,
                community=community,
            )

    async def _packed(self, found: AdvancedEvidence, context: ComposeContext) -> ComposeContext:
        """Fits every prompt section to its budget; only the token counts reach the trace."""
        if self._context_packer is None:
            return context
        with self._telemetry.step(CONTEXT_PACK_STEP) as span:
            packed = await self._context_packer.pack(
                PackInput(
                    # English, like the evidence it ranks sentences against.
                    question=found.query,
                    sub_queries=found.subqueries,
                    evidence=context.evidence,
                    history=context.history,
                    memories=context.memories,
                    summary=context.summary,
                    web=context.web,
                    attachments=context.attachments,
                    reference=context.reference,
                )
            )
            span.set_section_tokens({section.value: n for section, n in packed.tokens.items()})
            if packed.degraded:
                # Fell back to plain truncation; the turn still answers, but the trace shows it.
                span.set_status("degraded")
        return ComposeContext(
            evidence=packed.evidence,
            history=list(packed.history),
            memories=list(packed.memories),
            summary=packed.summary,
            web=packed.web,
            attachments=packed.attachments,
            reference=packed.reference,
        )

    async def community_prompt(
        self, request: TurnRequest, emotion: EmotionState
    ) -> tuple[CommunityPrompt | None, EmotionState]:
        """Fenced channel context, plus the speaker's mood blended with the room's (CONV-005)."""
        channel = request.community
        if channel is None:
            return None, emotion
        state = (
            await self._community.load(channel.guild_id, channel.channel_id)
            if self._community is not None
            else ChannelState()
        )
        blended = emotion.read_with(speaker=emotion)
        self._blend_ambient(blended, state.ambient or {})
        prompt = self._community_builder.prompt(
            channel.lines,
            speaker_name=channel.speaker_name,
            channel_name=channel.channel_name,
            guild_name=channel.guild_name,
            topic_summary=state.topic_summary,
            ambient=AmbientMoodManager.describe_ambient_mood(
                state.ambient, self._notice_levels()
            ),
        )
        return prompt, blended

    def _notice_levels(self) -> NoticeLevels:
        """The blend flag also moves the room note's levels from absolute to baseline-relative."""
        if self._ambient_blend_weights is None:
            return LEGACY_LEVELS
        return AmbientMoodManager.SHIFT_LEVELS

    def _blend_ambient(self, emotion: EmotionState, ambient: Mapping[str, float]) -> None:
        if self._ambient_blend_weights is None:
            AmbientMoodManager.synthesize_ambient_into_emotion(emotion, dict(ambient))
            return
        AmbientMoodManager.blend_ambient_into_emotion(
            emotion, ambient, self._ambient_blend_weights
        )
