"""Reads and updates a channel's shared topic and mood for v2 turns (CONV-005)."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any
from uuid import UUID

from app.domain.interfaces.background_jobs import IDurableBackgroundJobQueue
from app.domain.interfaces.cache_provider import ICacheProvider
from app.domain.interfaces.community_state import ICommunityStateStore
from app.domain.interfaces.observability import IOperationalTelemetry, NoopOperationalTelemetry
from app.domain.models.background_job import (
    BackgroundJobSubmission,
    BackgroundJobType,
    CommunitySummaryPayload,
    with_trace_link,
)
from app.domain.models.community_context import ChannelState
from app.domain.models.community_state import CommunityTurn
from app.domain.services.community.ambient_manager import AmbientMoodManager
from app.domain.services.community.topic_summarizer import CommunityTopicSummarizer
from app.domain.services.guardrails.pii_redaction import PiiRedactor
from app.domain.value_objects.persona_identity import PERSONA_NAME
from app.infrastructure.cache.redis.community_keys import ambient_mood_key
from app.infrastructure.logging.logger import get_logger
from app.shared.utils.user_identity import normalize_user_id

log = get_logger(__name__)
FALLBACK_SPEAKER = "member"


class RedisCommunityContext:
    def __init__(
        self,
        cache: ICacheProvider,
        store: ICommunityStateStore,
        summarizer: CommunityTopicSummarizer,
        session_factory: Callable[[], Any],
        queue: IDurableBackgroundJobQueue,
        pii: PiiRedactor | None = None,
        telemetry: IOperationalTelemetry | None = None,
    ) -> None:
        self._cache = cache
        self._store = store
        self._summarizer = summarizer
        self._pii = pii or PiiRedactor()
        self._sessions = session_factory
        self._queue = queue
        self._telemetry = telemetry or NoopOperationalTelemetry()

    async def load(self, guild_id: str, channel_id: str) -> ChannelState:
        try:
            stored = await self._cache.get_json(ambient_mood_key(guild_id))
            topic = await self._cache.get(
                CommunityTopicSummarizer.summary_cache_key(channel_id, guild_id)
            )
        except Exception as error:  # noqa: BLE001 - channel context is optional; a cache failure must not fail the turn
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
        owner: str,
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
                    assistant_message=self._line(PERSONA_NAME, answer, True),
                    ambient_delta=dict(ambient_delta),
                ),
            )
        except Exception as error:  # noqa: BLE001 - the answer is already stored; a state update failure must not undo it
            log.warning("Community turn not recorded", error_type=type(error).__name__)
            return
        if result.applied and result.message_count % self._summarizer.SUMMARIZE_INTERVAL == 0:
            await self._enqueue_summary(guild_id, channel_id, owner, result.message_count)

    def _line(self, speaker: str, content: str, is_bot: bool) -> dict[str, object]:
        return {
            "speaker_name": speaker,
            "content": self._pii.redact(content).value,
            "is_bot": is_bot,
        }

    async def _enqueue_summary(
        self, guild_id: str, channel_id: str, owner: str, message_count: int
    ) -> None:
        """One durable job per channel and interval bucket, so a replay never queues a second."""
        user_id = normalize_user_id(owner)
        bucket = message_count // self._summarizer.SUMMARIZE_INTERVAL
        job = BackgroundJobSubmission(
            job_type=BackgroundJobType.COMMUNITY_SUMMARY,
            idempotency_key=f"community-summary:{guild_id}:{channel_id}:{bucket}",
            payload=CommunitySummaryPayload(user_id, guild_id, channel_id, None).as_json(),
            principal_id=user_id,
            tenant_id=guild_id,
        )
        submission = with_trace_link(job, self._telemetry.current_traceparent())
        try:
            async with self._sessions() as session:
                await self._queue.enqueue(session, submission)
                await session.commit()
        except Exception as error:  # noqa: BLE001 - the answer is already stored; a lost summary job is retried at the next bucket
            log.warning("Topic summary not queued", error_type=type(error).__name__)
