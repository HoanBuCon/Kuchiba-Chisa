from __future__ import annotations

import asyncio
import uuid
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from time import monotonic
from typing import Any

from app.domain.entities.emotion import EmotionState
from app.domain.interfaces.background_jobs import IDurableBackgroundJobQueue
from app.domain.interfaces.cache_provider import ICacheProvider
from app.domain.interfaces.embedding_provider import IEmbeddingProvider
from app.domain.interfaces.llm_provider import (
    BaseLLMAdapter,
    LLMCallBudget,
    LLMPurpose,
    StructuredPrompt,
)
from app.domain.interfaces.observability import (
    HistogramSignal,
    IOperationalTelemetry,
    NoopOperationalTelemetry,
    TelemetryDimensions,
    TraceOperation,
)
from app.domain.interfaces.repositories import (
    IConversationRepository,
    IEmotionRepository,
    IUserRepository,
)
from app.domain.interfaces.session import IDbSession
from app.domain.interfaces.uow import IUnitOfWork
from app.domain.interfaces.vector_store import IVectorStore
from app.domain.services.attachment_manifest import AttachmentManifest
from app.domain.services.chat_pipeline.context import ChatContext
from app.domain.services.chat_pipeline.stage import PipelineStage
from app.shared.utils.logger import get_logger

log = get_logger(__name__)

class ChatEngineBusyError(Exception):
    """Raised when a user's chat request is already being processed (per-user lock not acquired)."""
    def __init__(self, user_id: str) -> None:
        self.user_id = user_id
        super().__init__(f"Chat engine busy for user {user_id} — concurrent request rejected")

@dataclass(frozen=True)
class ChatExecutionResult:
    """Typed terminal chat state; citations are server-validated evidence IDs."""

    reply_text: str
    emotions: dict[str, float]
    images_processed: list[dict[str, Any]]
    attached_images: list[AttachmentManifest]
    citation_ids: list[str]

    def legacy_tuple(
        self,
    ) -> tuple[str, dict[str, float], list[dict[str, Any]], list[AttachmentManifest]]:
        """Preserve the internal legacy call contract while API callers migrate."""
        return self.reply_text, self.emotions, self.images_processed, self.attached_images


class ChatPipeline:
    _STAGE_NAMES = {
        "InitializationStage": "initialization",
        "IntentStage": "intent",
        "CacheStage": "cache",
        "ToolRoutingStage": "tool_routing",
        "RAGStage": "rag",
        "ContextBuildingStage": "context_building",
        "ProviderPiiRedactionStage": "provider_pii_redaction",
        "LLMGenerationStage": "llm_generation",
        "EmotionUpdateStage": "emotion_update",
        "PersistenceStage": "persistence",
        "CacheUpdateStage": "cache_update",
        "BackgroundTaskStage": "background_task",
    }

    def __init__(
        self,
        stages: list[PipelineStage],
        telemetry: IOperationalTelemetry | None = None,
    ) -> None:
        self.stages = stages
        self.telemetry = telemetry or NoopOperationalTelemetry()

    async def execute(self, context: ChatContext) -> ChatContext:
        pipeline_started = monotonic()
        with self.telemetry.span(
            TraceOperation.CHAT_PIPELINE, TelemetryDimensions()
        ) as pipeline_span:
            try:
                for stage in self.stages:
                    stage_name = self._STAGE_NAMES.get(type(stage).__name__, "other")
                    dimensions = TelemetryDimensions(stage=stage_name)
                    stage_started = monotonic()
                    with self.telemetry.span(
                        TraceOperation.PIPELINE_STAGE, dimensions
                    ) as stage_span:
                        try:
                            context = await stage.process(context)
                        except BaseException:
                            stage_span.set_status("error", "unhandled")
                            raise
                        else:
                            stage_span.set_status("ok")
                        finally:
                            self.telemetry.observe(
                                HistogramSignal.PIPELINE_STAGE_DURATION,
                                monotonic() - stage_started,
                                dimensions,
                            )
            except BaseException:
                pipeline_span.set_status("error", "unhandled")
                raise
            else:
                pipeline_span.set_status("ok")
                return context
            finally:
                self.telemetry.observe(
                    HistogramSignal.CHAT_PIPELINE_DURATION,
                    monotonic() - pipeline_started,
                    TelemetryDimensions(),
                )

class ChatEngine:
    """
    Production-grade chat orchestrator using Phase 1-10 pipeline.
    This is now a facade over the ChatPipeline.
    """
    def __init__(
        self,
        pipeline: ChatPipeline,
        uow_factory: Callable[[IDbSession], IUnitOfWork],
        cache_provider: ICacheProvider,
        emotion_repo_factory: Callable[[IDbSession], IEmotionRepository],
        conv_repo_factory: Callable[[IDbSession], IConversationRepository],
        user_repo_factory: Callable[[IDbSession], IUserRepository],
        db_session_factory: Callable[[], AbstractAsyncContextManager[IDbSession]],
        # The following are needed for background tasks that weren't extracted
        llm: BaseLLMAdapter,
        embedder: IEmbeddingProvider,
        vector_store: IVectorStore,
        background_job_queue: IDurableBackgroundJobQueue | None = None,
        llm_max_calls: int = 2,
        llm_deadline_seconds: float = 60.0,
    ):
        self.pipeline = pipeline
        self.uow_factory = uow_factory
        self.cache = cache_provider
        self.cache_provider = cache_provider
        self.emotion_repo_factory = emotion_repo_factory
        self.conv_repo_factory = conv_repo_factory
        self.user_repo_factory = user_repo_factory
        
        self.llm = llm
        self.embedder = embedder
        self.vector_store = vector_store
        self.background_job_queue = background_job_queue
        self.llm_max_calls = llm_max_calls
        self.llm_deadline_seconds = llm_deadline_seconds
        
        self.db_session_factory = db_session_factory

    async def get_emotion_state(self, session: IDbSession, user_id: str) -> EmotionState:
        from app.shared.utils.user_identity import normalize_user_id
        user_uuid = normalize_user_id(user_id)
        
        # Mutable state is canonical in PostgreSQL; Redis is a post-commit projection.
        user_repo = self.user_repo_factory(session)
        await user_repo.get_or_create_user(user_uuid)
        emotion_repo = self.emotion_repo_factory(session)
        emotion = await emotion_repo.get_emotion_state(user_uuid)
        return emotion

    async def get_history(self, session: IDbSession, user_id: str, limit: int = 50) -> list[dict[str, str]]:
        from app.shared.utils.user_identity import normalize_user_id
        user_uuid = normalize_user_id(user_id)
        user_repo = self.user_repo_factory(session)
        conv_repo = self.conv_repo_factory(session)
        
        await user_repo.get_or_create_user(user_uuid)
        conv_id = await conv_repo.get_or_create_conversation(user_uuid)
        return await conv_repo.get_recent_history(user_uuid, conv_id, limit)

    async def chat(
        self,
        session: IDbSession,
        user_id: str,
        user_message: str,
        on_token: Callable[[str], Any] | None = None,
        images: list[str] | None = None,
        is_ephemeral_reference: bool = False,
        is_guest: bool = False,
    ) -> tuple[str, dict[str, float], list[dict[str, Any]], list[AttachmentManifest]]:
        result = await self.chat_detailed(
            session=session,
            user_id=user_id,
            user_message=user_message,
            on_token=on_token,
            images=images,
            is_ephemeral_reference=is_ephemeral_reference,
            is_guest=is_guest,
        )
        return result.legacy_tuple()

    async def chat_detailed(
        self,
        session: IDbSession,
        user_id: str,
        user_message: str,
        on_token: Callable[[str], Any] | None = None,
        images: list[str] | None = None,
        is_ephemeral_reference: bool = False,
        is_guest: bool = False,
    ) -> ChatExecutionResult:
        log.info("Starting ChatEngine cycle", user_id=user_id, has_images=bool(images))

        # ── Per-user distributed lock to prevent race conditions (TTL 120s) ──
        lock_key = f"chisa:chat_lock:{user_id}"
        acquired = await self.cache.acquire_lock(lock_key, ttl=120)
        if not acquired:
            log.warning("Chat lock not acquired — concurrent request for same user", user_id=user_id)
            raise ChatEngineBusyError(user_id)
        lease_lost = asyncio.Event()
        stop_heartbeat = asyncio.Event()
        heartbeat = asyncio.create_task(
            self._renew_chat_lock(lock_key, acquired, stop_heartbeat, lease_lost)
        )
        try:
            result = await self._chat_inner(
                session=session,
                user_id=user_id,
                user_message=user_message,
                on_token=on_token,
                images=images,
                is_ephemeral_reference=is_ephemeral_reference,
                is_guest=is_guest,
            )
            if lease_lost.is_set():
                raise ChatEngineBusyError(user_id)
            if not await self.cache.renew_lock(lock_key, acquired, ttl=120):
                raise ChatEngineBusyError(user_id)
            await session.commit()
            return result
        finally:
            stop_heartbeat.set()
            await heartbeat
            await self.cache.release_lock(lock_key, token=acquired)

    async def community_chat(
        self,
        session: IDbSession,
        channel_id: str,
        user_id: str,
        user_message: str,
        speaker_name: str,
        channel_name: str = "general",
        guild_id: str | None = None,
        guild_name: str | None = None,
        recent_messages: list[Any] | None = None,
        on_token: Callable[[str], Any] | None = None,
        images: list[str] | None = None,
        is_ephemeral_reference: bool = False,
    ) -> tuple[str, dict[str, float], list[dict[str, Any]], list[AttachmentManifest]]:
        result = await self.community_chat_detailed(
            session=session,
            channel_id=channel_id,
            user_id=user_id,
            user_message=user_message,
            speaker_name=speaker_name,
            channel_name=channel_name,
            guild_id=guild_id,
            guild_name=guild_name,
            recent_messages=recent_messages,
            on_token=on_token,
            images=images,
            is_ephemeral_reference=is_ephemeral_reference,
        )
        return result.legacy_tuple()

    async def community_chat_detailed(
        self,
        session: IDbSession,
        channel_id: str,
        user_id: str,
        user_message: str,
        speaker_name: str,
        channel_name: str = "general",
        guild_id: str | None = None,
        guild_name: str | None = None,
        recent_messages: list[Any] | None = None,
        on_token: Callable[[str], Any] | None = None,
        images: list[str] | None = None,
        is_ephemeral_reference: bool = False,
    ) -> ChatExecutionResult:
        log.info(
            "Starting ChatEngine Community cycle",
            channel_id=channel_id,
            speaker_id=user_id,
            speaker_name=speaker_name,
            channel_name=channel_name,
            has_images=bool(images),
        )

        # ── Per-speaker distributed lock to prevent race conditions (TTL 120s) ──
        lock_key = f"chisa:chat_lock:{user_id}"
        acquired = await self.cache.acquire_lock(lock_key, ttl=120)
        if not acquired:
            log.warning("Community chat lock not acquired — concurrent request for same speaker", user_id=user_id)
            raise ChatEngineBusyError(user_id)
        lease_lost = asyncio.Event()
        stop_heartbeat = asyncio.Event()
        heartbeat = asyncio.create_task(
            self._renew_chat_lock(lock_key, acquired, stop_heartbeat, lease_lost)
        )
        try:
            context = ChatContext(
                session=session,
                user_id=user_id,
                user_message=user_message,
                on_token=on_token,
                is_community=True,
                channel_id=channel_id,
                guild_id=guild_id,
                channel_name=channel_name,
                guild_name=guild_name,
                speaker_name=speaker_name,
                recent_community_messages=recent_messages or [],
                images=images or [],
                is_ephemeral_reference=is_ephemeral_reference,
                llm_call_budget=self._new_llm_call_budget(),
            )
            context = await self.pipeline.execute(context)
            result = ChatExecutionResult(
                reply_text=context.chisa_reply,
                emotions=context.updated_emotions,
                images_processed=context.images_processed,
                attached_images=context.attached_images,
                citation_ids=context.citation_ids,
            )
            if lease_lost.is_set():
                raise ChatEngineBusyError(user_id)
            if not await self.cache.renew_lock(lock_key, acquired, ttl=120):
                raise ChatEngineBusyError(user_id)
            await session.commit()
            return result
        finally:
            stop_heartbeat.set()
            await heartbeat
            await self.cache.release_lock(lock_key, token=acquired)

    async def _renew_chat_lock(
        self,
        lock_key: str,
        token: str,
        stop: asyncio.Event,
        lease_lost: asyncio.Event,
    ) -> None:
        while not stop.is_set():
            try:
                await asyncio.wait_for(stop.wait(), timeout=40.0)
                return
            except TimeoutError:
                if not await self.cache.renew_lock(lock_key, token, ttl=120):
                    lease_lost.set()
                    return

    async def _chat_inner(
        self,
        session: IDbSession,
        user_id: str,
        user_message: str,
        on_token: Callable[[str], Any] | None = None,
        images: list[str] | None = None,
        is_ephemeral_reference: bool = False,
        is_guest: bool = False,
    ) -> ChatExecutionResult:
        try:
            # Run Chat Pipeline (CacheStage handles pure-lore caching internally)
            context = ChatContext(
                session=session,
                user_id=user_id,
                user_message=user_message,
                on_token=on_token,
                images=images or [],
                is_ephemeral_reference=is_ephemeral_reference,
                is_guest=is_guest,
                llm_call_budget=self._new_llm_call_budget(),
            )
            context = await self.pipeline.execute(context)
            return ChatExecutionResult(
                reply_text=context.chisa_reply,
                emotions=context.updated_emotions,
                images_processed=context.images_processed,
                attached_images=context.attached_images,
                citation_ids=context.citation_ids,
            )
            
        except Exception as e:
            log.warning("Production chat generation failed, saving user message as failed", user_id=user_id, error=str(e))
            # Use a separate session to persist the failed message, because the outer
            # get_db_session dependency will roll back the original session on exception.
            try:
                from app.shared.utils.user_identity import normalize_user_id
                user_uuid = normalize_user_id(user_id)
                async with self.db_session_factory() as fail_session:
                    conv_repo = self.conv_repo_factory(fail_session)
                    conv_id = await conv_repo.get_or_create_conversation(user_uuid)
                    await conv_repo.save_message(conv_id, user_uuid, "user", user_message, is_success=False)
                    await fail_session.commit()
            except Exception as db_err:
                log.error("Failed to save failed message to database in production pipeline", error=str(db_err))
            raise e

    async def _unified_auto_summarize(
        self,
        user_id: str,
        conv_id: Any,
        *,
        propagate_errors: bool = False,
        source_revision: int | None = None,
    ) -> None:
        """
        Background auto-summarization workflow for Private 1-on-1 DM triggered every 10 interactions.
        1. Loads previous summary (from PostgreSQL or Redis) + last 20 messages (10 interaction turns).
        2. Cleans debug noise/emotion blocks from transcript.
        3. Generates concise narrative summary (80-120 words) in Vietnamese.
        4. Saves to PostgreSQL and synchronizes with Redis cache (TTL 7 days).
        """
        log.info("Starting background auto-summarization...", user_id=user_id, conv_id=str(conv_id))
        async with self.db_session_factory() as session:
            try:
                from app.domain.services.community.transcript_formatter import (
                    ChannelTranscriptFormatter,
                )
                from app.shared.utils.user_identity import normalize_user_id

                user_uuid = normalize_user_id(user_id)
                conv_uuid = uuid.UUID(str(conv_id)) if isinstance(conv_id, (str, uuid.UUID)) else conv_id
                conv_repo = self.conv_repo_factory(session)
                user_repo = self.user_repo_factory(session)

                # 1. Load previous summary & stats
                previous_summary = await conv_repo.get_latest_summary(user_uuid, conv_uuid)

                stats = await user_repo.get_user_stats(user_uuid)
                is_full_refresh = stats and stats.interaction_count > 0 and stats.interaction_count % 100 == 0

                # 2. Load recent 10 pairs of messages (20 messages = 10 user + 10 assistant)
                msgs = await conv_repo.get_recent_history(user_uuid, conv_uuid, limit=20)
                if not msgs:
                    log.info("No messages to auto-summarize", conv_id=str(conv_uuid))
                    return

                # Clean debug noise and emotion blocks from transcript
                cleaned_lines = []
                for m in msgs:
                    cleaned_content = ChannelTranscriptFormatter.clean_message_content(m.get("content", ""))
                    if cleaned_content:
                        cleaned_lines.append(f"{m.get('role', 'user').upper()}: {cleaned_content}")

                new_transcript = "\n".join(cleaned_lines)
                if not new_transcript:
                    return

                # 3. Output JSON Schema
                AUTO_SUMMARIZE_SCHEMA = {
                    "type": "object",
                    "properties": {
                        "summary": {
                            "type": "string",
                            "description": "Concise standalone narrative summary in Vietnamese describing Senpai's life/mood, ongoing topics, and relationship dynamics (80-120 words)."
                        }
                    },
                    "required": ["summary"]
                }

                MERGE_SYSTEM_PROMPT = (
                    "You are an Auto-Summarizer for an anime AI Companion (Kuchiba Chisa) in Private 1-on-1 DM.\n"
                    "Your job is to UPDATE the rolling conversation summary by integrating new conversation messages into the previous summary.\n\n"
                    "CRITICAL RULES:\n"
                    "1. Output a standalone, concise narrative in Vietnamese (80-120 words) describing: Senpai's current life/mood updates, key topics discussed, and relationship progression with Chisa.\n"
                    "2. Retain important ongoing context from the previous summary while prioritizing newest discussions.\n"
                    "3. Do not include individual timestamps, roleplay metadata, or emotion debug blocks.\n"
                    "Return valid JSON matching schema: {\"summary\": \"...\"}"
                )

                FRESH_SYSTEM_PROMPT = (
                    "You are an Auto-Summarizer for an anime AI Companion (Kuchiba Chisa) in Private 1-on-1 DM.\n"
                    "Analyze the conversation transcript and provide a concise narrative summary in Vietnamese (80-120 words).\n\n"
                    "CRITICAL RULES:\n"
                    "1. Summarize Senpai's current life/mood updates, key topics discussed, and relationship progression with Chisa.\n"
                    "2. Output must be a clear, standalone paragraph in Vietnamese (80-120 words).\n"
                    "Return valid JSON matching schema: {\"summary\": \"...\"}"
                )

                if previous_summary and previous_summary.strip() and not is_full_refresh:
                    user_message = (
                        f"1. Previous conversation summary (Bản tóm tắt chu kỳ trước):\n{previous_summary}\n\n"
                        f"2. Recent conversation messages (Diễn biến 10 lượt trò chuyện vừa qua):\n{new_transcript}"
                    )
                    system_prompt = MERGE_SYSTEM_PROMPT
                    log.info("Auto-summarize: Incremental merge mode", conv_id=str(conv_uuid))
                else:
                    user_message = f"Conversation messages transcript:\n{new_transcript}"
                    system_prompt = FRESH_SYSTEM_PROMPT
                    log.info("Auto-summarize: Fresh mode", conv_id=str(conv_uuid))

                prompt = StructuredPrompt(
                    system=system_prompt,
                    history=[],
                    user_message=user_message,
                    response_schema=AUTO_SUMMARIZE_SCHEMA,
                    temperature=0.3,
                    retrieved_memories=[],
                    retrieved_lore=[],
                    rag_decisions={"use_deep_thinking": False},
                    purpose=LLMPurpose.PRIVATE_SUMMARY,
                )

                response = await self.llm.generate(prompt)
                parsed = response.parsed or {}
                summary_text = str(parsed.get("summary", "")).strip()

                if summary_text:
                    effective_source_revision = (
                        stats.interaction_count
                        if source_revision is None
                        else source_revision
                    )
                    published = await conv_repo.update_summary_if_newer(
                        conv_uuid,
                        summary_text,
                        source_revision=effective_source_revision,
                    )
                    if published is not None:
                        if self.background_job_queue is None:
                            raise RuntimeError("Summary cache projection queue is unavailable")
                        from app.domain.models.background_job import (
                            BackgroundJobSubmission,
                            BackgroundJobType,
                            PrivateSummaryCachePayload,
                        )

                        cache_payload = PrivateSummaryCachePayload(
                            user_id=user_uuid,
                            conversation_id=conv_uuid,
                            summary_revision=published.revision,
                            source_revision=published.source_revision,
                        )
                        await self.background_job_queue.enqueue(
                            session,
                            BackgroundJobSubmission(
                                job_type=BackgroundJobType.PRIVATE_SUMMARY_CACHE,
                                idempotency_key=(
                                    f"private-summary-cache:{conv_uuid}:{published.revision}"
                                ),
                                payload=cache_payload.as_json(),
                                principal_id=user_uuid,
                            ),
                        )
                    await session.commit()
                    log.info(
                        "Conversation summary transaction committed",
                        conv_id=str(conv_uuid),
                        applied=published is not None,
                    )
                else:
                    log.warning("Auto-summarize produced empty summary_text", conv_id=str(conv_uuid))

            except Exception as e:
                log.error(
                    "Failed to run background auto-summarization",
                    error_type=type(e).__name__,
                    user_id=user_id,
                )
                if propagate_errors:
                    raise

    def _new_llm_call_budget(self) -> LLMCallBudget:
        return LLMCallBudget.with_deadline(
            max_calls=self.llm_max_calls,
            timeout_seconds=self.llm_deadline_seconds,
        )

