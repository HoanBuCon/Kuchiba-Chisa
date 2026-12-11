from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from functools import cached_property, lru_cache
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.chat_turns import AdvancedTurnService
from app.application.entity_images import IMAGE_ROUTE_PREFIX, EntityImageService
from app.application.security.signed_image_url import UPLOAD_DOMAIN_TAG, ImageUrlSigner
from app.application.uploaded_images import UPLOAD_ROUTE_PREFIX, UploadedImageService
from app.config.settings import settings
from app.domain.interfaces.embedding_provider import IEmbeddingProvider
from app.domain.interfaces.llm_provider import BaseLLMAdapter
from app.domain.interfaces.memory_facts import IFactRecorder
from app.domain.interfaces.memory_text_store import IMemoryTextStore
from app.domain.interfaces.personal_context import ICoreMemoryStore
from app.domain.interfaces.session import IDbSession
from app.domain.interfaces.threads import IChannelModeCeilings, IThreadStore
from app.domain.services.agent_tools.registry import ToolRegistry
from app.domain.services.chat_engine import ChatEngine
from app.domain.services.community.topic_summarizer import CommunityTopicSummarizer
from app.domain.services.context_builder import ContextBuilder
from app.domain.services.memory_extractor import MemoryExtractor
from app.infrastructure.ingestion.entity_image_store import FileImageVault
from app.infrastructure.vector.qdrant.qdrant_service import qdrant_service


def _ambient_blend_weights() -> dict[str, float] | None:
    """Per-channel weights of the room mood in the speaker's prompt; None keeps the overwrite."""
    if not settings.RESONA_V3_AMBIENT_BLEND:
        return None
    return {
        "joy": settings.RESONA_AMBIENT_WEIGHT_JOY,
        "sadness": settings.RESONA_AMBIENT_WEIGHT_SADNESS,
        "irritation": settings.RESONA_AMBIENT_WEIGHT_IRRITATION,
        "shyness": settings.RESONA_AMBIENT_WEIGHT_SHYNESS,
        "curiosity": settings.RESONA_AMBIENT_WEIGHT_CURIOSITY,
        "comfort": settings.RESONA_AMBIENT_WEIGHT_COMFORT,
    }


def _ambient_stimulus_gain() -> float:
    """How strongly one speaker moves the room; 1.0 (v1 pace) unless the blend flag is on."""
    return settings.RESONA_AMBIENT_STIMULUS_GAIN if settings.RESONA_V3_AMBIENT_BLEND else 1.0


def _build_composer(llm: Any, appraisal: bool) -> Any:
    """The Composer: the legacy reply with its sentiment, or a reply labelled by a separate call."""
    from app.domain.services.knowledge.composer import GroundedComposer
    from app.domain.services.persona_v2 import (
        CompanionContextBuilder,
        GroundedContextBuilder,
        LabelledCompanionContextBuilder,
        LabelledGroundedContextBuilder,
    )

    if appraisal:
        pair: tuple[ContextBuilder, ContextBuilder] = (
            LabelledGroundedContextBuilder(),
            LabelledCompanionContextBuilder(),
        )
    else:
        pair = GroundedContextBuilder(), CompanionContextBuilder()
    grounded, companion = pair
    return GroundedComposer(
        llm,
        grounded,
        companion_builder=companion,
        citations_v2=settings.CHAT_CITATIONS_V2,
    )


def _turn_appraisal(llm: Any, telemetry: Any) -> Any:
    """Labels the act before the reply when appraisal is on; else nothing (EMO-002)."""
    if not settings.RESONA_V3_APPRAISAL:
        return None
    from app.application.turn_appraisal import TurnAppraisal
    from app.domain.services.emotion_engine import EmotionEngine
    from app.domain.services.emotion_labeller import EmotionLabeller
    from app.domain.services.resona.turn_update import TurnFlags

    flags = TurnFlags(
        decay_on_read=settings.RESONA_V3_DECAY_ON_READ,
        relationship_on=settings.RESONA_V3_RELATIONSHIP,
        mood_on=settings.RESONA_V3_MOOD,
    )
    return TurnAppraisal(
        EmotionLabeller(llm, telemetry=telemetry),
        EmotionEngine(),
        flags,
        settings.RESONA_LABEL_WAIT_SECONDS,
    )


def _require_async_session(session: IDbSession) -> AsyncSession:
    """Validate the infrastructure session at the composition boundary."""
    if not isinstance(session, AsyncSession):
        raise TypeError("AppContainer repository factories require SQLAlchemy AsyncSession.")
    return session

def _personal_data_purge(session: IDbSession):
    from app.infrastructure.database.repositories.core_memory_store import (
        SqlAlchemyPersonalDataPurge,
    )

    return SqlAlchemyPersonalDataPurge(session)


class AppContainer:
    """Dependency Injection Container for the application."""

    @cached_property
    def http_client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            timeout=httpx.Timeout(
                settings.LLM_CALL_TIMEOUT_SECONDS,
                connect=settings.LLM_CONNECT_TIMEOUT_SECONDS,
            ),
            follow_redirects=True,
        )

    async def aclose_http_clients(self) -> None:
        """Close only the clients this process actually created."""
        for name in ("http_client", "inference_http_client"):
            if name in self.__dict__:
                await self.__dict__[name].aclose()

    @cached_property
    def inference_http_client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=settings.INFERENCE_URL, timeout=settings.INFERENCE_TIMEOUT_SECONDS
        )

    @cached_property
    def inference_embedder(self):
        from app.infrastructure.inference.client import InferenceEmbeddingClient

        return InferenceEmbeddingClient(
            self.inference_http_client,
            model_name=settings.EMBEDDING_MODEL,
            max_batch=settings.INFERENCE_MAX_BATCH,
        )

    @cached_property
    def embedder(self) -> IEmbeddingProvider:
        from app.infrastructure.cache.redis.redis_service import redis_service
        from app.infrastructure.embeddings.cached_embedder import CachedEmbeddingProvider

        return CachedEmbeddingProvider(self.inference_embedder, redis_service)

    @cached_property
    def llm(self) -> BaseLLMAdapter:
        from app.infrastructure.llm.gateway_factory import build_llm_gateway

        return build_llm_gateway(config=settings, http_client=self.http_client)

    @cached_property
    def context_builder(self) -> ContextBuilder:
        return ContextBuilder()

    @cached_property
    def memory_extractor(self) -> MemoryExtractor:
        return MemoryExtractor(
            llm=self.llm,
            embedder=self.embedder,
            vector_store=qdrant_service,
            text_store=self.memory_text_store,
            fact_recorder=self.fact_recorder,
        )

    @cached_property
    def fact_recorder(self) -> IFactRecorder:
        from app.infrastructure.database.engine import AsyncSessionFactory
        from app.infrastructure.database.repositories.fact_recorder import PostgresFactRecorder

        return PostgresFactRecorder(AsyncSessionFactory)

    @cached_property
    def memory_text_store(self) -> IMemoryTextStore:
        from app.infrastructure.database.engine import AsyncSessionFactory
        from app.infrastructure.database.repositories.memory_text_store import (
            PostgresMemoryTextStore,
        )

        return PostgresMemoryTextStore(AsyncSessionFactory)

    @cached_property
    def vector_store(self):
        return qdrant_service

    @cached_property
    def manage_personal_memory_use_case(self):
        from app.application.usecases.manage_personal_memory import ManagePersonalMemoryUseCase
        from app.infrastructure.database.repositories.memory_fact_repository import (
            SqlAlchemyMemoryFactRepository,
        )

        return ManagePersonalMemoryUseCase(
            text_store=self.memory_text_store,
            embedder=self.embedder,
            vector_store=qdrant_service,
            fact_repo_factory=SqlAlchemyMemoryFactRepository,
        )

    @cached_property
    def entity_resolver(self) -> Any:
        from app.domain.services.rag.entity_resolver import EntityResolver
        res = EntityResolver()
        res.load()
        return res

    @cached_property
    def cross_encoder_reranker(self):
        """Construct the explicitly configured RAG-05 reranker adapter."""
        from app.infrastructure.rag.reranker_factory import build_cross_encoder_reranker

        return build_cross_encoder_reranker(
            config=settings,
            http_client=self.http_client,
            inference_client=self.inference_http_client,
        )

    @cached_property
    def background_job_queue(self):
        from app.infrastructure.database.engine import AsyncSessionFactory
        from app.infrastructure.database.repositories.background_job_queue import (
            PostgresDurableBackgroundJobQueue,
        )

        return PostgresDurableBackgroundJobQueue(
            AsyncSessionFactory,
            retry_base_seconds=settings.WORKER_RETRY_BASE_SECONDS,
            retry_max_seconds=settings.WORKER_RETRY_MAX_SECONDS,
        )

    @cached_property
    def community_state_store(self):
        from app.infrastructure.cache.redis.community_state_store import (
            RedisCommunityStateStore,
        )
        from app.infrastructure.cache.redis.redis_service import get_redis_client

        return RedisCommunityStateStore(get_redis_client())

    @cached_property
    def chat_engine(self) -> ChatEngine:
        from app.domain.services.chat_engine import ChatPipeline
        from app.domain.services.chat_pipeline.stages.background_task_stage import (
            BackgroundTaskStage,
        )
        from app.domain.services.chat_pipeline.stages.cache_stage import CacheStage
        from app.domain.services.chat_pipeline.stages.cache_update_stage import CacheUpdateStage
        from app.domain.services.chat_pipeline.stages.context_building_stage import (
            ContextBuildingStage,
        )
        from app.domain.services.chat_pipeline.stages.emotion_update_stage import EmotionUpdateStage
        from app.domain.services.chat_pipeline.stages.initialization_stage import (
            InitializationStage,
        )
        from app.domain.services.chat_pipeline.stages.intent_stage import IntentStage
        from app.domain.services.chat_pipeline.stages.llm_generation_stage import LLMGenerationStage
        from app.domain.services.chat_pipeline.stages.persistence_stage import PersistenceStage
        from app.domain.services.chat_pipeline.stages.provider_pii_redaction_stage import (
            ProviderPiiRedactionStage,
        )
        from app.domain.services.chat_pipeline.stages.rag_stage import RAGStage
        from app.domain.services.chat_pipeline.stages.tool_routing_stage import ToolRoutingStage
        from app.domain.services.emotion_engine import EmotionEngine
        from app.domain.services.guardrails import PromptLeakageGuard
        from app.domain.services.intent_classifier import IntentClassifier
        from app.domain.services.lore_answer_cache import (
            LoreAnswerCacheContract,
            LoreAnswerCachePolicy,
        )
        from app.domain.services.tool_router import LLMToolRouter
        from app.infrastructure.cache.redis.redis_service import redis_service
        from app.infrastructure.database.engine import AsyncSessionFactory
        from app.infrastructure.database.repositories.conversation_repository import (
            SqlAlchemyConversationRepository,
        )
        from app.infrastructure.database.repositories.emotion_repository import (
            SqlAlchemyEmotionRepository,
        )
        from app.infrastructure.database.repositories.lore_parent import LoreParentRepository
        from app.infrastructure.database.repositories.privacy_preference import (
            SqlAlchemyPrivacyPreferenceRepository,
        )
        from app.infrastructure.database.repositories.user_repository import (
            SqlAlchemyUserRepository,
        )
        from app.infrastructure.database.uow import UnitOfWork
        from app.infrastructure.llm.gateway_factory import generation_policy_fingerprint
        from app.infrastructure.observability import operational_telemetry

        def user_repo_factory(session: IDbSession):
            return SqlAlchemyUserRepository(_require_async_session(session))

        def emotion_repo_factory(session: IDbSession):
            return SqlAlchemyEmotionRepository(_require_async_session(session))

        def conversation_repo_factory(session: IDbSession):
            return SqlAlchemyConversationRepository(_require_async_session(session))

        def privacy_repo_factory(session: IDbSession):
            return SqlAlchemyPrivacyPreferenceRepository(_require_async_session(session))

        def unit_of_work_factory(session: IDbSession):
            return UnitOfWork(_require_async_session(session))
        
        entity_resolver = self.entity_resolver
        intent_classifier = IntentClassifier(llm=self.llm, embedder=self.embedder, entity_resolver=entity_resolver)
        lore_answer_cache = LoreAnswerCacheContract(
            LoreAnswerCachePolicy(
                generation_fingerprint=generation_policy_fingerprint(settings),
                prompt_semantics_version=settings.LORE_ANSWER_CACHE_PROMPT_VERSION,
                grounding_contract_version=settings.LORE_ANSWER_CACHE_GROUNDING_VERSION,
                ttl_seconds=settings.LORE_ANSWER_CACHE_TTL_SECONDS,
            )
        )
        
        # Tools registration
        from app.domain.services.tools.emotion_report import EmotionReportAgentTool
        from app.domain.services.tools.summarize import ConversationSummarizerAgentTool
        from app.domain.services.tools.web_search import WebSearchAgentTool
        from app.infrastructure.search.providers import (
            DDGScraperSearchProvider,
            SerperSearchProvider,
            TavilySearchProvider,
        )
        
        web_search_providers = [
            TavilySearchProvider(http_client=self.http_client),
            SerperSearchProvider(http_client=self.http_client),
            DDGScraperSearchProvider(http_client=self.http_client),
        ]
        
        from app.infrastructure.search.safe_page_fetcher import SafePageFetcher

        # B-1: search-result URLs are untrusted. Every hop is validated, pinned to
        # a public address and size-bounded; redirects are never auto-followed.
        safe_page_fetcher = SafePageFetcher(
            self.http_client,
            max_bytes=settings.WEB_FETCH_MAX_BYTES,
            max_redirects=settings.WEB_FETCH_MAX_REDIRECTS,
            timeout_seconds=settings.WEB_FETCH_TIMEOUT_SECONDS,
        )

        async def fetch_page(url: str) -> str:
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7",
            }
            if "wikipedia.org" in url:
                headers["User-Agent"] = "KuchibaChisa/2.1 (contact: bot@chisa.ai) Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
            return await safe_page_fetcher.fetch(url, headers)

        agent_tools = [
            WebSearchAgentTool(providers=web_search_providers, page_fetcher=fetch_page),
            ConversationSummarizerAgentTool(),
            EmotionReportAgentTool()
        ]
        
        tool_router = LLMToolRouter(llm=self.llm, embedder=self.embedder, tools=agent_tools)
        emotion_engine = EmotionEngine()

        # Build stages
        # To handle the _auto_summarize_conversation and _summarize_and_store_memories callbacks,
        # we will create a partial ChatEngine and attach the callbacks to it.
        # But wait, we can just instantiate ChatEngine and pass its methods to stages!
        
        # We need a two-step initialization for ChatEngine because stages need callbacks, 
        # and ChatEngine needs pipeline.
        
        # Instantiate RAG dependencies
        from app.domain.services.rag.assessor import ContextAssessor
        from app.domain.services.rag.pipeline import RAGPipeline
        from app.domain.services.rag.retriever_guild_memory import GuildMemoryRetriever
        from app.domain.services.rag.retriever_image_memory import ImageMemoryRetriever
        from app.domain.services.rag.retriever_lore import LoreRetriever
        from app.domain.services.rag.retriever_memory import MemoryRetriever
        from app.domain.services.rag.thinking_loop import ThinkingLoopAgent
        
        rag_pipeline = RAGPipeline(
            memory_retriever=MemoryRetriever(vector_store=qdrant_service),
            guild_memory_retriever=GuildMemoryRetriever(vector_store=qdrant_service),
            image_memory_retriever=ImageMemoryRetriever(vector_store=qdrant_service),
            lore_retriever=LoreRetriever(
                vector_store=qdrant_service,
                lore_parent_repo_factory=LoreParentRepository,
                cross_encoder_reranker=self.cross_encoder_reranker,
                telemetry=operational_telemetry,
            ),
            assessor=ContextAssessor(),
            thinking_loop_agent=ThinkingLoopAgent(),
            entity_resolver=entity_resolver
        )
        
        from app.domain.services.rag.query_rewriter import QueryRewriter
        query_rewriter = QueryRewriter(llm=self.llm, entity_resolver=entity_resolver)

        # Let's instantiate ChatPipeline first, we can use a lambda to defer the callback.
        stages = [
            InitializationStage(
                user_repo_factory=user_repo_factory,
                emotion_repo_factory=emotion_repo_factory,
                conv_repo_factory=conversation_repo_factory,
                cache_provider=redis_service,
                privacy_repo_factory=privacy_repo_factory,
            ),
            IntentStage(
                intent_classifier=intent_classifier,
                embedder=self.embedder,
                query_rewriter=query_rewriter,
                conv_repo_factory=conversation_repo_factory,
                telemetry=operational_telemetry,
            ),
            CacheStage(
                cache=redis_service,
                corpus_identity_provider=qdrant_service,
                contract=lore_answer_cache,
                telemetry=operational_telemetry,
            ),
            ToolRoutingStage(
                tool_router=tool_router,
                cache=redis_service,
                conv_repo_factory=conversation_repo_factory,
                emotion_repo_factory=emotion_repo_factory,
            ),
            RAGStage(
                llm=self.llm,
                embedder=self.embedder,
                tool_router=tool_router,
                rag_pipeline=rag_pipeline
            ),
            ContextBuildingStage(
                context_builder=self.context_builder,
            ),
            ProviderPiiRedactionStage(),
            LLMGenerationStage(
                llm=self.llm,
                output_leakage_guard=PromptLeakageGuard(),
                telemetry=operational_telemetry,
            ),
            EmotionUpdateStage(
                emotion_engine=emotion_engine,
                emotion_repo_factory=emotion_repo_factory,
                cache_provider=redis_service,
            ),
            PersistenceStage(
                user_repo_factory=user_repo_factory,
                conv_repo_factory=conversation_repo_factory,
                cache_provider=redis_service,
            ),
            CacheUpdateStage(
                cache=redis_service,
                corpus_identity_provider=qdrant_service,
                contract=lore_answer_cache,
                telemetry=operational_telemetry,
            ),
            BackgroundTaskStage(
                job_queue=self.background_job_queue,
                topic_summarizer=CommunityTopicSummarizer(llm=self.llm, cache=redis_service),
            )
        ]

        
        pipeline = ChatPipeline(stages=stages, telemetry=operational_telemetry)
        
        engine = ChatEngine(
            pipeline=pipeline,
            uow_factory=unit_of_work_factory,
            cache_provider=redis_service,
            emotion_repo_factory=emotion_repo_factory,
            conv_repo_factory=conversation_repo_factory,
            user_repo_factory=user_repo_factory,
            db_session_factory=AsyncSessionFactory,
            llm=self.llm,
            embedder=self.embedder,
            vector_store=qdrant_service,
            background_job_queue=self.background_job_queue,
            llm_max_calls=settings.LLM_CALL_MAX_ATTEMPTS,
            llm_deadline_seconds=settings.LLM_REQUEST_DEADLINE_SECONDS,
        )
        return engine

    @cached_property
    def memory_policy_service(self):
        from app.application.privacy import MemoryPolicyService
        from app.infrastructure.database.repositories.conversation_repository import (
            SqlAlchemyConversationRepository,
        )
        from app.infrastructure.database.repositories.privacy_preference import (
            SqlAlchemyPrivacyPreferenceRepository,
        )
        from app.infrastructure.database.repositories.user_repository import (
            SqlAlchemyUserRepository,
        )
        from app.infrastructure.storage.factory import get_image_storage_provider

        def user_repo_factory(session: IDbSession):
            return SqlAlchemyUserRepository(_require_async_session(session))

        def privacy_repo_factory(session: IDbSession):
            return SqlAlchemyPrivacyPreferenceRepository(_require_async_session(session))

        def conversation_repo_factory(session: IDbSession):
            return SqlAlchemyConversationRepository(_require_async_session(session))

        return MemoryPolicyService(
            user_repo_factory=user_repo_factory,
            conversation_repo_factory=conversation_repo_factory,
            privacy_repo_factory=privacy_repo_factory,
            vector_store=qdrant_service,
            image_storage=get_image_storage_provider(),
            personal_data_factory=_personal_data_purge,
        )

    @cached_property
    def clear_user_memory_use_case(self):
        from app.application.usecases.clear_user_memory import ClearUserMemoryUseCase
        from app.infrastructure.cache.redis.redis_service import redis_service
        from app.infrastructure.database.repositories.conversation_repository import (
            SqlAlchemyConversationRepository,
        )
        from app.infrastructure.database.repositories.emotion_repository import (
            SqlAlchemyEmotionRepository,
        )
        from app.infrastructure.database.repositories.erasure_job_repository import (
            ErasureJobRepository,
        )
        from app.infrastructure.database.repositories.user_repository import (
            SqlAlchemyUserRepository,
        )
        from app.infrastructure.database.uow import UnitOfWork
        from app.infrastructure.storage.factory import get_image_storage_provider

        return ClearUserMemoryUseCase(
            uow_factory=UnitOfWork,
            user_repo_factory=SqlAlchemyUserRepository,
            emotion_repo_factory=SqlAlchemyEmotionRepository,
            conv_repo_factory=SqlAlchemyConversationRepository,
            erasure_repo_factory=ErasureJobRepository,
            vector_store=qdrant_service,
            cache_provider=redis_service,
            image_storage=get_image_storage_provider(),
            personal_data_factory=_personal_data_purge,
        )

    @cached_property
    def clear_community_memory_use_case(self):
        from app.application.usecases.clear_community_memory import ClearCommunityMemoryUseCase
        from app.infrastructure.cache.redis.redis_service import RedisService
        from app.infrastructure.database.repositories.erasure_job_repository import (
            ErasureJobRepository,
        )

        return ClearCommunityMemoryUseCase(
            vector_store=qdrant_service,
            cache_provider=RedisService(),
            erasure_repo_factory=ErasureJobRepository,
        )

    @cached_property
    def clear_guild_memory_use_case(self):
        from app.application.usecases.clear_guild_memory import ClearGuildMemoryUseCase
        from app.infrastructure.database.repositories.guild_member_repository import (
            GuildMemberRepository,
        )

        return ClearGuildMemoryUseCase(
            clear_user=self.clear_user_memory_use_case,
            clear_community=self.clear_community_memory_use_case,
            directory_factory=GuildMemberRepository,
        )

    @cached_property
    def request_guild_clear_use_case(self):
        from app.application.usecases.request_guild_clear import RequestGuildClearUseCase
        from app.infrastructure.database.repositories.guild_clear_jobs import (
            PostgresGuildClearJobs,
        )

        return RequestGuildClearUseCase(
            queue=self.background_job_queue,
            jobs_factory=PostgresGuildClearJobs,
        )


# Global container instance
    @cached_property
    def account_auth_service(self):
        """Email/password + external-identity account service (server-derived identity)."""
        from datetime import timedelta

        from app.application.security.accounts import AccountAuthService
        from app.infrastructure.database.repositories.account_repository import (
            SqlAlchemyAccountRepository,
        )
        from app.infrastructure.security.jwt_authenticator import jwt_authenticator
        from app.infrastructure.security.password_hasher import PasswordHasher

        return AccountAuthService(
            repo_factory=lambda session: SqlAlchemyAccountRepository(
                _require_async_session(session)
            ),
            password_hasher=PasswordHasher(),
            token_issuer=jwt_authenticator,
            refresh_ttl=timedelta(days=settings.JWT_REFRESH_EXPIRE_DAYS),
            verification_ttl=timedelta(hours=settings.EMAIL_VERIFICATION_TTL_HOURS),
            reset_ttl=timedelta(minutes=settings.PASSWORD_RESET_TTL_MINUTES),
            email_cooldown=timedelta(seconds=settings.ACCOUNT_EMAIL_COOLDOWN_SECONDS),
            email_daily_limit=settings.ACCOUNT_EMAIL_DAILY_LIMIT,
        )

    @cached_property
    def guest_thread_transfer_service(self):
        """Moves a consenting guest's threads into their account (IAM-008)."""
        from app.application.security.guest_transfer import GuestThreadTransferService
        from app.infrastructure.database.engine import AsyncSessionFactory
        from app.infrastructure.database.repositories.thread_store import (
            PostgresGuestThreadTransfer,
        )

        return GuestThreadTransferService(PostgresGuestThreadTransfer(AsyncSessionFactory))

    @cached_property
    def authz_service(self):
        """Effective permissions and role changes, computed from the database (IAM-002)."""
        from app.application.security.authz_service import AuthzService
        from app.infrastructure.cache.redis.authz_snapshot_cache import (
            RedisAuthzSnapshotCache,
        )
        from app.infrastructure.cache.redis.redis_service import redis_service
        from app.infrastructure.database.repositories.authz_repository import (
            SqlAlchemyAuthzRepository,
        )
        from app.infrastructure.security.postgres_role_audit import (
            PostgresRoleAuditSink,
        )

        return AuthzService(
            repo_factory=lambda session: SqlAlchemyAuthzRepository(
                _require_async_session(session)
            ),
            cache=RedisAuthzSnapshotCache(redis_service),
            audit=PostgresRoleAuditSink(),
        )

    @cached_property
    def admin_audit_log(self):
        """Read, verify and export side of the append-only admin audit (SEC-ADM-007)."""
        from app.infrastructure.security.postgres_role_audit import PostgresAdminAuditLog

        return PostgresAdminAuditLog()

    @cached_property
    def admin_mfa_service(self):
        """Admin TOTP enrollment, verification and step-up freshness (SEC-ADM-002/006)."""
        from app.application.security.admin_mfa_service import AdminMfaService
        from app.infrastructure.database.repositories.admin_mfa_repository import (
            SqlAlchemyMfaRepository,
        )
        from app.infrastructure.security.totp_engine import (
            DerivedKeyMfaSecretVault,
            PyOtpTotpEngine,
        )

        return AdminMfaService(
            repo_factory=lambda session: SqlAlchemyMfaRepository(_require_async_session(session)),
            totp=PyOtpTotpEngine(),
            vault=DerivedKeyMfaSecretVault(settings.SECRET_KEY),
        )

    @cached_property
    def admin_session_service(self):
        """Admin sign-in and the Admin session, separate from chat sessions (SEC-ADM-003)."""
        from app.application.security.admin_session_service import AdminSessionService
        from app.infrastructure.database.repositories.admin_session_repository import (
            SqlAlchemyAdminSessionRepository,
        )

        return AdminSessionService(
            repo_factory=lambda session: SqlAlchemyAdminSessionRepository(
                _require_async_session(session)
            ),
            accounts=self.account_auth_service,
            authz=self.authz_service,
            mfa=self.admin_mfa_service,
        )

    @cached_property
    def account_email_dispatcher(self):
        """Account e-mail over SMTP; disabled (and sign-up with it) when SMTP is unset."""
        from app.application.security.account_email import AccountEmailDispatcher
        from app.infrastructure.cache.redis.redis_service import redis_service
        from app.infrastructure.email.smtp_sender import SmtpEmailSender

        password = settings.SMTP_PASSWORD
        return AccountEmailDispatcher(
            sender=SmtpEmailSender(
                host=settings.SMTP_HOST,
                port=settings.SMTP_PORT,
                security=settings.SMTP_SECURITY,
                username=settings.SMTP_USERNAME,
                password=password.get_secret_value() if password else "",
                sender=settings.SMTP_FROM,
                timeout_seconds=settings.SMTP_TIMEOUT_SECONDS,
            ),
            public_app_url=settings.PUBLIC_APP_URL,
            daily_counter=redis_service.incr_with_ttl,
            daily_limit=settings.EMAIL_DAILY_GLOBAL_LIMIT,
            verification_ttl_hours=settings.EMAIL_VERIFICATION_TTL_HOURS,
            reset_ttl_minutes=settings.PASSWORD_RESET_TTL_MINUTES,
        )

    @cached_property
    def chat_admission_control(self):
        """Daily LLM cost quotas and the Discord-workload → web-account boundary."""
        from app.application.security.chat_admission import (
            ChatAdmissionControl,
            ChatQuotaLimits,
        )
        from app.infrastructure.cache.redis.redis_service import redis_service
        from app.infrastructure.database.repositories.account_repository import (
            SqlAlchemyAccountRepository,
        )

        async def account_exists(session, account_id):
            repo = SqlAlchemyAccountRepository(_require_async_session(session))
            return await repo.account_exists(account_id)

        return ChatAdmissionControl(
            store=redis_service,
            limits=ChatQuotaLimits.from_settings(settings),
            enabled=settings.CHAT_QUOTA_ENABLED,
            account_exists=account_exists,
        )

    @cached_property
    def google_identity_provider(self):
        """Google OIDC adapter, or None when Google sign-in is not configured."""
        if not settings.google_oauth_enabled:
            return None
        from app.infrastructure.security.google_oidc import GoogleOidcProvider

        secret = settings.GOOGLE_OAUTH_CLIENT_SECRET
        return GoogleOidcProvider(
            client_id=str(settings.GOOGLE_OAUTH_CLIENT_ID),
            client_secret=secret.get_secret_value() if secret else "",
            redirect_uri=str(settings.GOOGLE_OAUTH_REDIRECT_URI),
            http_client=self.http_client,
            timeout_seconds=settings.GOOGLE_OAUTH_TIMEOUT_SECONDS,
        )

    @cached_property
    def human_check(self):
        """Turnstile verifier while enabled, otherwise a pass-through."""
        from app.infrastructure.security.turnstile import NoOpHumanCheck, TurnstileHumanCheck

        secret = settings.TURNSTILE_SECRET_KEY
        if not (settings.TURNSTILE_ENABLED and secret):
            return NoOpHumanCheck()
        return TurnstileHumanCheck(
            secret_key=secret.get_secret_value(),
            http_client=self.http_client,
            timeout_seconds=settings.TURNSTILE_TIMEOUT_SECONDS,
        )

    @cached_property
    def discord_identity_provider(self):
        """Discord OAuth2 adapter, or None when Discord sign-in is not configured."""
        if not settings.discord_oauth_enabled:
            return None
        from app.infrastructure.security.discord_oauth import DiscordOAuthProvider

        secret = settings.DISCORD_OAUTH_CLIENT_SECRET
        return DiscordOAuthProvider(
            client_id=str(settings.DISCORD_OAUTH_CLIENT_ID),
            client_secret=secret.get_secret_value() if secret else "",
            redirect_uri=str(settings.DISCORD_OAUTH_REDIRECT_URI),
            http_client=self.http_client,
            timeout_seconds=settings.DISCORD_OAUTH_TIMEOUT_SECONDS,
        )


container = AppContainer()


@dataclass(frozen=True)
class ChatTurnRuntime:
    threads: IThreadStore
    turns: AdvancedTurnService
    core_memory: ICoreMemoryStore
    agent_tools: ToolRegistry
    channel_ceilings: IChannelModeCeilings


@lru_cache(maxsize=1)
def get_entity_image_service() -> EntityImageService:
    """Built from settings alone, so serving an image never loads the corpus."""
    return EntityImageService(
        FileImageVault(Path(settings.INGESTION_DATA_DIR)),
        ImageUrlSigner(settings.SECRET_KEY, settings.IMAGE_URL_TTL_SECONDS),
        IMAGE_ROUTE_PREFIX,
    )


@lru_cache(maxsize=1)
def get_uploaded_image_service() -> UploadedImageService:
    """Signed links for user uploads; the stored /static/uploads URLs stay valid input."""
    return UploadedImageService(
        Path(settings.VISION_LOCAL_STORAGE_DIR),
        ImageUrlSigner(
            settings.SECRET_KEY, settings.IMAGE_URL_TTL_SECONDS, domain_tag=UPLOAD_DOMAIN_TAG
        ),
        settings.VISION_STORAGE_BASE_URL,
        UPLOAD_ROUTE_PREFIX,
    )


log = logging.getLogger(__name__)

_chat_turn_runtime: ChatTurnRuntime | None = None
_chat_turn_runtime_lock = asyncio.Lock()
# Calibrated per reranker scale on golden v2 (docs/r2-plan.md); none wrongly abstained.
RERANK_MIN_SCORES = {"jina": 0.20, "local": -0.5}


def _register_web_search(agent_tools: ToolRegistry) -> None:
    """Paid search is opt-in, so without the flag and key the planner never sees the tool."""
    if not (settings.ENABLE_PAID_SEARCH and settings.TAVILY_API_KEY):
        log.info("web_search tool not registered: paid search is off or has no key")
        return
    from app.domain.services.agent_tools.web_tools import web_search_tool
    from app.infrastructure.search.providers import TavilySearchProvider
    from app.infrastructure.search.web_search_adapter import ProviderWebSearch

    provider = TavilySearchProvider(http_client=container.http_client)
    agent_tools.register(web_search_tool(ProviderWebSearch(provider)))


_DEFAULT_WEB_ALLOWED_DOMAINS = type(settings).model_fields["ADV_WEB_ALLOWED_DOMAINS"].default


def _advanced_web_context() -> Any:
    """Advanced-turn web search; off without the flag, paid search and a key (ADV-013)."""
    if not (settings.ADV_WEB and settings.ENABLE_PAID_SEARCH and settings.TAVILY_API_KEY):
        return None
    from app.domain.services.knowledge.web_context import WebContext
    from app.infrastructure.cache.redis.redis_service import redis_service
    from app.infrastructure.observability import operational_telemetry
    from app.infrastructure.search.providers import TavilySearchProvider
    from app.infrastructure.search.web_search_adapter import ProviderWebSearch

    return WebContext(
        ProviderWebSearch(TavilySearchProvider(http_client=container.http_client)),
        _web_settings(),
        cache=redis_service,
        telemetry=operational_telemetry,
    )


def _web_settings() -> Any:
    """Tier lists, unless the legacy allowlist was changed: then it is the wiki tier (ADV-013)."""
    from app.domain.services.knowledge.web_context import (
        WebSettings,
        parse_community_sources,
        parse_domains,
    )

    legacy = settings.ADV_WEB_ALLOWED_DOMAINS != _DEFAULT_WEB_ALLOWED_DOMAINS
    return WebSettings(
        parse_domains(settings.ADV_WEB_ALLOWED_DOMAINS) if legacy else (),
        settings.ADV_WEB_TIMEOUT_SECONDS,
        settings.ADV_WEB_MAX_RESULTS,
        settings.ADV_WEB_CACHE_TTL_SECONDS,
        theory_max_results=settings.ADV_WEB_THEORY_MAX_RESULTS,
        official_domains=parse_domains(settings.ADV_WEB_OFFICIAL_DOMAINS),
        wiki_domains=() if legacy else parse_domains(settings.ADV_WEB_WIKI_DOMAINS),
        community_sources=parse_community_sources(settings.ADV_WEB_COMMUNITY_SOURCES),
        patient_timeout_seconds=settings.ADV_WEB_PATIENT_TIMEOUT_SECONDS,
        canon_cache_ttl_seconds=settings.ADV_WEB_CANON_CACHE_TTL_SECONDS,
    )


async def _ingest_transient_images(inputs: list[str]) -> list[dict[str, Any]]:
    """Fetches (SSRF-safe) and sanitizes images in memory only; nothing reaches disk (CH-001)."""
    from app.domain.services.image_ingestion import ImageIngestionService

    return await ImageIngestionService().ingest_images(
        inputs, save_to_disk=False, is_ephemeral=True
    )


async def _build_chat_turn_runtime() -> ChatTurnRuntime:
    from app.application.agent_bulkhead import AgentBulkhead
    from app.application.ingestion.vector_stage import staging_collection
    from app.domain.ingestion.entity_linking import EntityLinker
    from app.domain.ingestion.units import Collection
    from app.domain.services.agent_runtime.limits import AgentLimits
    from app.domain.services.agent_tools.knowledge_tools import (
        DialogueSearch,
        build_knowledge_registry,
    )
    from app.domain.services.agent_tools.memory_context_tools import memory_context_tools
    from app.domain.services.knowledge.advanced_retrieval import AdvancedRetrieval
    from app.domain.services.knowledge.context_packer import ContextPacker, PackerSettings
    from app.domain.services.knowledge.lore_search import LoreSearchService, LoreSearchSettings
    from app.domain.services.knowledge.question_router import QuestionRouter
    from app.domain.services.knowledge.structured_tools import StructuredTools
    from app.domain.services.rag.retriever_memory import MemoryRetriever
    from app.domain.services.token_cost import TokenPrices
    from app.infrastructure.agent.langgraph_runtime import LangGraphAgentRuntime
    from app.infrastructure.cache.redis.agent_checkpoint_store import RedisAgentCheckpointStore
    from app.infrastructure.cache.redis.community_context import RedisCommunityContext
    from app.infrastructure.cache.redis.global_agent_slots import RedisGlobalAgentSlots
    from app.infrastructure.cache.redis.redis_service import redis_service
    from app.infrastructure.cache.redis.turn_lock import RedisTurnLock
    from app.infrastructure.database.engine import AsyncSessionFactory
    from app.infrastructure.database.repositories.channel_mode_store import (
        PostgresChannelModeCeilings,
    )
    from app.infrastructure.database.repositories.core_memory_store import (
        PostgresCoreMemoryStore,
    )
    from app.infrastructure.database.repositories.knowledge_store import PostgresKnowledgeStore
    from app.infrastructure.database.repositories.thread_store import PostgresThreadStore
    from app.infrastructure.database.repositories.thread_summary_store import (
        PostgresThreadSummaryStore,
    )
    from app.infrastructure.database.repositories.turn_commit import PostgresTurnCommit
    from app.infrastructure.knowledge.explicit_memory import PostgresExplicitMemoryWriter
    from app.infrastructure.knowledge.llm_image_describer import LlmImageDescriber
    from app.infrastructure.knowledge.llm_query_translator import LlmQueryTranslator
    from app.infrastructure.knowledge.llm_question_understander import LlmQuestionUnderstander
    from app.infrastructure.knowledge.llm_refiner import LlmRefiner
    from app.infrastructure.knowledge.parent_text_source import PostgresParentTextSource
    from app.infrastructure.knowledge.personal_context import PostgresPersonalContext
    from app.infrastructure.knowledge.qdrant_lore_index import QdrantLoreIndex
    from app.infrastructure.observability import operational_telemetry
    from app.infrastructure.vector.qdrant.qdrant_service import get_qdrant_client

    version = settings.KNOWLEDGE_CORPUS_VERSION
    if not version:
        raise RuntimeError("CHAT_V2_ENABLED requires KNOWLEDGE_CORPUS_VERSION")
    knowledge = await PostgresKnowledgeStore(AsyncSessionFactory).load(version)
    client = get_qdrant_client()
    linker = EntityLinker.from_knowledge(knowledge, use_han_viet=settings.ENTITY_LINK_HAN_VIET)
    reranker = container.cross_encoder_reranker
    search = LoreSearchService(
        QdrantLoreIndex(client, staging_collection(Collection.CANON, version)),
        container.embedder,
        LlmQueryTranslator(container.llm, redis_service),
        linker,
        [reranker] if reranker is not None else [],
        LoreSearchSettings(min_scores=RERANK_MIN_SCORES),
    )
    advanced_web = _advanced_web_context()
    flow = AdvancedRetrieval(
        search,
        StructuredTools(knowledge, version),
        QuestionRouter(knowledge),
        QdrantLoreIndex(client, staging_collection(Collection.DIALOGUE, version)),
        telemetry=operational_telemetry,
        subqueries_enabled=settings.ADV_SUBQUERIES,
        corrective_enabled=settings.ADV_CORRECTIVE,
        refiner=LlmRefiner(container.llm) if settings.ADV_CORRECTIVE else None,
        web_available=advanced_web is not None,
    )
    appraisal = settings.RESONA_V3_APPRAISAL
    composer = _build_composer(container.llm, appraisal)
    threads = PostgresThreadStore(AsyncSessionFactory)
    core_memory = PostgresCoreMemoryStore(AsyncSessionFactory)
    personal = PostgresPersonalContext(
        AsyncSessionFactory,
        MemoryRetriever(vector_store=qdrant_service),
        container.embedder,
        core_memory,
        decay_on_read=settings.RESONA_V3_DECAY_ON_READ,
        relationship=settings.RESONA_V3_RELATIONSHIP,
        mood=settings.RESONA_V3_MOOD,
        appraisal=appraisal,
    )
    agent_tools = build_knowledge_registry(
        retrieval=flow,
        search=search,
        structured=StructuredTools(knowledge, version),
        dialogue=DialogueSearch(
            QdrantLoreIndex(client, staging_collection(Collection.DIALOGUE, version)),
            container.embedder,
        ),
    )
    for tool in memory_context_tools(
        neighbours=QdrantLoreIndex(client, staging_collection(Collection.CANON, version)),
        recall=personal,
    ):
        agent_tools.register(tool)
    _register_web_search(agent_tools)
    agent_tools.instrument(operational_telemetry)
    prices = TokenPrices(
        settings.LLM_PRICE_INPUT_PER_MTOK,
        settings.LLM_PRICE_CACHED_INPUT_PER_MTOK,
        settings.LLM_PRICE_OUTPUT_PER_MTOK,
    )
    agent_limits = AgentLimits(
        max_llm_calls=settings.AGENT_MAX_LLM_CALLS,
        max_tool_calls=settings.AGENT_MAX_TOOL_CALLS,
        deadline_seconds=settings.AGENT_DEADLINE_SECONDS,
        max_planner_tokens=settings.AGENT_MAX_PLANNER_TOKENS,
        max_results_per_call=settings.AGENT_MAX_RESULTS_PER_CALL,
        max_result_chars=settings.AGENT_MAX_RESULT_CHARS,
        max_cost_usd=settings.AGENT_MAX_COST_USD,
        prices=prices,
    )
    turns = AdvancedTurnService(
        threads,
        flow,
        composer,
        personal=personal,
        linker=linker,
        images=get_entity_image_service(),
        understander=LlmQuestionUnderstander(
            container.llm,
            redis_service,
            telemetry=operational_telemetry,
            plan=settings.ADV_SUBQUERIES,
        ),
        commit=PostgresTurnCommit(
            AsyncSessionFactory,
            queue=container.background_job_queue,
            telemetry=operational_telemetry,
            relationship=settings.RESONA_V3_RELATIONSHIP,
            mood=settings.RESONA_V3_MOOD,
            appraisal=appraisal,
        ),
        explicit_memory=PostgresExplicitMemoryWriter(
            AsyncSessionFactory, container.memory_extractor
        ),
        lock=RedisTurnLock(redis_service),
        summaries=PostgresThreadSummaryStore(AsyncSessionFactory),
        history_token_budget=settings.CHAT_HISTORY_TOKEN_BUDGET,
        summary_trigger_tokens=settings.CHAT_SUMMARY_TRIGGER_TOKENS,
        prices=prices,
        telemetry=operational_telemetry,
        agent=LangGraphAgentRuntime(
            agent_tools, container.llm, agent_limits, linker.link, operational_telemetry
        ),
        agent_limits=agent_limits,
        corrective=settings.ADV_CORRECTIVE,
        appraisal=_turn_appraisal(container.llm, operational_telemetry),
        agent_bulkhead=AgentBulkhead(
            settings.AGENT_MAX_CONCURRENT_TURNS,
            operational_telemetry,
            RedisGlobalAgentSlots(redis_service),
            settings.AGENT_MAX_CONCURRENT_TURNS_GLOBAL,
        ),
        agent_checkpoints=RedisAgentCheckpointStore(redis_service),
        interrupt_ttl_seconds=settings.AGENT_INTERRUPT_TTL_SECONDS,
        image_describer=LlmImageDescriber(container.llm, _ingest_transient_images),
        context_packer=(
            ContextPacker(
                PackerSettings(parent_expansion=settings.ADV_PARENT_EXPANSION),
                embedder=container.embedder,
                parents=(
                    PostgresParentTextSource(AsyncSessionFactory)
                    if settings.ADV_PARENT_EXPANSION
                    else None
                ),
            )
            if settings.ADV_CONTEXT_PACKER
            else None
        ),
        web=advanced_web,
        citations_v2=settings.CHAT_CITATIONS_V2,
        ambient_blend_weights=_ambient_blend_weights(),
        ambient_stimulus_gain=_ambient_stimulus_gain(),
        community_context=RedisCommunityContext(
            redis_service,
            container.community_state_store,
            CommunityTopicSummarizer(llm=container.llm, cache=redis_service),
            AsyncSessionFactory,
            container.background_job_queue,
            telemetry=operational_telemetry,
        ),
    )
    return ChatTurnRuntime(
        threads, turns, core_memory, agent_tools, PostgresChannelModeCeilings(AsyncSessionFactory)
    )


async def get_chat_turn_runtime() -> ChatTurnRuntime:
    """Built once, because it loads a whole corpus release into memory."""
    global _chat_turn_runtime
    async with _chat_turn_runtime_lock:
        if _chat_turn_runtime is None:
            _chat_turn_runtime = await _build_chat_turn_runtime()
    return _chat_turn_runtime


def get_chat_engine() -> ChatEngine:
    """FastAPI Dependency for injecting ChatEngine."""
    return container.chat_engine

def get_clear_user_memory_use_case():
    """FastAPI Dependency for injecting ClearUserMemoryUseCase."""
    return container.clear_user_memory_use_case

def get_manage_personal_memory_use_case():
    """FastAPI dependency for MEM-008 view, edit and delete of personal memory."""
    return container.manage_personal_memory_use_case


def get_clear_community_memory_use_case():
    """FastAPI Dependency for injecting ClearCommunityMemoryUseCase."""
    return container.clear_community_memory_use_case


def get_request_guild_clear_use_case():
    """FastAPI dependency that queues the durable guild erasure."""
    return container.request_guild_clear_use_case


def get_memory_policy_service():
    """FastAPI dependency for SAFE-02 consent transitions."""
    return container.memory_policy_service


def get_account_auth_service():
    """FastAPI dependency for registered-account authentication."""
    return container.account_auth_service


def get_guest_thread_transfer_service():
    """FastAPI dependency for the guest-to-account thread transfer."""
    return container.guest_thread_transfer_service


def get_authz_service():
    """FastAPI dependency for RBAC permission checks."""
    return container.authz_service


def get_admin_audit_log():
    """FastAPI dependency for reading the admin audit log."""
    return container.admin_audit_log


def get_admin_mfa_service():
    """FastAPI dependency for Admin MFA and step-up checks."""
    return container.admin_mfa_service


def get_admin_session_service():
    """FastAPI dependency for Admin sign-in and Admin session checks."""
    return container.admin_session_service


def get_google_identity_provider():
    """FastAPI dependency for the optional Google OIDC provider."""
    return container.google_identity_provider


def get_discord_identity_provider():
    """FastAPI dependency for the optional Discord OAuth provider."""
    return container.discord_identity_provider


def get_human_check():
    """FastAPI dependency for the Turnstile human check (no-op while disabled)."""
    return container.human_check


def get_account_email_dispatcher():
    """FastAPI dependency for verification / password-reset e-mail delivery."""
    return container.account_email_dispatcher


def get_chat_admission_control():
    """FastAPI dependency for LLM cost quotas and workload target checks."""
    return container.chat_admission_control

async def get_vector_store():
    return qdrant_service

async def get_entity_resolver():
    from app.domain.services.rag.entity_resolver import EntityResolver
    resolver = EntityResolver()
    resolver.load()
    return resolver

async def get_embedder():
    return container.embedder
