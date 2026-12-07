"""Reads and updates a channel's shared topic and mood for v2 turns (CONV-005)."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from uuid import UUID

from app.domain.interfaces.cache_provider import ICacheProvider
from app.domain.interfaces.community_state import ICommunityStateStore
from app.domain.models.community_context import ChannelState
from app.domain.models.community_state import CommunityTurn
from app.domain.services.community.ambient_manager import AmbientMoodManager
from app.domain.services.community.topic_summarizer import CommunityTopicSummarizer
from app.domain.services.guardrails.pii_redaction import PiiRedactor
from app.infrastructure.logging.logger import get_logger

log = get_logger(__name__)
BOT_NAME = "Chisa"
FALLBACK_SPEAKER = "member"


def ambient_key(guild_id: str) -> str:
    return f"chisa:guild:{guild_id}:ambient_mood"


class RedisCommunityContext:
    def __init__(
        self,
        cache: ICacheProvider,
        store: ICommunityStateStore,
        summarizer: CommunityTopicSummarizer,
        pii: PiiRedactor | None = None,
    ) -> None:
        self._cache = cache
        self._store = store
        self._summarizer = summarizer
        self._pii = pii or PiiRedactor()
        self._summaries: set[asyncio.Task[None]] = set()

    async def load(self, guild_id: str, channel_id: str) -> ChannelState:
        try:
            stored = await self._cache.get_json(ambient_key(guild_id))
            topic = await self._cache.get(
                CommunityTopicSummarizer.summary_cache_key(channel_id, guild_id)
            )
        except Exception as error:
            log.warning("Community state unreadable", error_type=type(error).__name__)
            return ChannelState()
        return ChannelState(
            topic_summary=topic.strip() if topic else None,
            ambient=AmbientMoodManager.calculate_decay(stored),
        )

    async def record_turn(
        self,
        *,
        guild_id: str,
        channel_id: str,
        turn_id: UUID,
        speaker_name: str,
        question: str,
        answer: str,
        ambient_delta: Mapping[str, float],
    ) -> None:
        event_id = str(turn_id)
        try:
            result = await self._store.apply_turn(
                guild_id=guild_id,
                channel_id=channel_id,
                turn=CommunityTurn(
                    event_id=event_id,
                    user_message=self._line(speaker_name or FALLBACK_SPEAKER, question, False),
                    assistant_message=self._line(BOT_NAME, answer, True),
                    ambient_delta=dict(ambient_delta),
                ),
            )
        except Exception as error:
            log.warning("Community turn not recorded", error_type=type(error).__name__)
            return
        if result.applied and result.message_count % self._summarizer.SUMMARIZE_INTERVAL == 0:
            self._summarize_later(guild_id, channel_id)

    def _line(self, speaker: str, content: str, is_bot: bool) -> dict[str, object]:
        return {
            "speaker_name": speaker,
            "content": self._pii.redact(content).value,
            "is_bot": is_bot,
        }

    def _summarize_later(self, guild_id: str, channel_id: str) -> None:
        task = asyncio.create_task(self._summarize(guild_id, channel_id))
        self._summaries.add(task)
        task.add_done_callback(self._summaries.discard)

    async def _summarize(self, guild_id: str, channel_id: str) -> None:
        try:
            snapshot = await self._store.snapshot(guild_id=guild_id, channel_id=channel_id)
            await self._summarizer.summarize_channel_topic(
                channel_id=channel_id,
                guild_id=guild_id,
                messages=snapshot.messages,
                previous_summary_snapshot=snapshot.topic_summary,
                source_revision=snapshot.state_revision,
            )
        except Exception as error:
            log.warning("Topic summary failed", error_type=type(error).__name__)
