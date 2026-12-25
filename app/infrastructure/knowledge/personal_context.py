"""RESONA, consent and memory recall for v2 turns, reusing v1 repositories (EMO-001, MEM-002)."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from sqlalchemy.exc import SQLAlchemyError

from app.domain.entities.emotion import EmotionState
from app.domain.interfaces.embedding_provider import (
    EmbeddingUnavailableError,
    IEmbeddingProvider,
)
from app.domain.interfaces.personal_context import (
    ICoreMemoryStore,
    PersonalContext,
    RecalledMemory,
)
from app.domain.services.core_memory import render_core_memory
from app.domain.services.emotion_engine import EmotionEngine
from app.domain.services.guardrails import ContentSource, GuardAction, InjectionGuard
from app.domain.services.memory_policy_resolution import resolve_memory_policy
from app.domain.services.rag.retriever_memory import MemoryRetriever
from app.domain.services.resona.turn_update import TurnFlags, build_mutation, read_state
from app.infrastructure.database.repositories.emotion_repository import (
    SqlAlchemyEmotionRepository,
)
from app.infrastructure.database.repositories.privacy_preference import (
    SqlAlchemyPrivacyPreferenceRepository,
)
from app.infrastructure.database.repositories.user_repository import SqlAlchemyUserRepository
from app.infrastructure.logging.logger import get_logger
from app.shared.utils.user_identity import normalize_user_id

MEMORY_COLLECTION = "memories"
RECALL_CANDIDATES = 10
RECALL_TOP_K = 5
QUERY_PREFIX = "query: "

log = get_logger(__name__)


class PostgresPersonalContext:
    def __init__(
        self,
        session_factory: Callable[[], Any],
        retriever: MemoryRetriever,
        embedder: IEmbeddingProvider,
        core_memory: ICoreMemoryStore,
        engine: EmotionEngine | None = None,
        injection_guard: InjectionGuard | None = None,
        decay_on_read: bool = False,
        relationship: bool = False,
        mood: bool = False,
        appraisal: bool = False,
    ) -> None:
        self._appraisal = appraisal
        self._relationship = relationship
        self._mood = mood
        self._sessions = session_factory
        self._retriever = retriever
        self._embedder = embedder
        self._core_memory = core_memory
        self._engine = engine or EmotionEngine()
        self._guard = injection_guard or InjectionGuard()
        self._flags = TurnFlags(decay_on_read, relationship, mood)

    def _as_read(self, emotion: EmotionState) -> EmotionState:
        """The state as it stands now (EMO-009); the stored row is never rewritten by a read."""
        return read_state(self._engine, emotion, self._flags)

    async def load(self, owner: str, *, is_guest: bool, question: str) -> PersonalContext:
        user_id = normalize_user_id(owner)
        async with self._sessions() as session:
            await SqlAlchemyUserRepository(session).get_or_create_user(user_id)
            stored = await SqlAlchemyEmotionRepository(session).get_emotion_state(user_id)
            emotion = self._as_read(stored)
            policy = await resolve_memory_policy(
                SqlAlchemyPrivacyPreferenceRepository(session), user_id, is_guest=is_guest
            )
            await session.commit()
        if not policy.allows_long_term_memory:
            return PersonalContext(emotion, stored_emotion=stored)
        memories, degraded = await self._memories(owner, str(user_id), emotion, question)
        return PersonalContext(emotion, memories, degraded, stored)

    async def _memories(
        self, owner: str, user_id: str, emotion: EmotionState, question: str
    ) -> tuple[tuple[str, ...], tuple[str, ...]]:
        lines: list[str] = []
        degraded: list[str] = []
        try:
            core = render_core_memory(await self._core_memory.get(owner))
            if core and self._is_safe(core):
                lines.append(core)
        except SQLAlchemyError:
            degraded.append("core_memory_failed")
        try:
            vector = await self._embedder.embed_text(question, prefix=QUERY_PREFIX)
        except EmbeddingUnavailableError:
            log.warning("Memory recall skipped: embedding unavailable")
            degraded.append("memory_embedding_unavailable")
            return tuple(lines), tuple(degraded)
        recalled = await self._retriever.retrieve_memories(
            collection=MEMORY_COLLECTION,
            query_vector=vector,
            user_id=user_id,
            current_emotion=emotion.values(),
            limit=RECALL_CANDIDATES,
            top_k=RECALL_TOP_K,
        )
        lines.extend(memory.text_content for memory in self._safe(recalled))
        return tuple(lines), tuple(degraded)

    async def recall(self, owner: str, query: str) -> tuple[RecalledMemory, ...]:
        user_id = normalize_user_id(owner)
        async with self._sessions() as session:
            policy = await resolve_memory_policy(
                SqlAlchemyPrivacyPreferenceRepository(session), user_id
            )
        if not policy.allows_long_term_memory:
            return ()
        try:
            vector = await self._embedder.embed_text(query, prefix=QUERY_PREFIX)
        except EmbeddingUnavailableError:
            log.warning("Memory recall skipped: embedding unavailable")
            return ()
        recalled = await self._retriever.retrieve_memories(
            collection=MEMORY_COLLECTION,
            query_vector=vector,
            user_id=str(user_id),
            limit=RECALL_CANDIDATES,
            top_k=RECALL_TOP_K,
        )
        return tuple(
            RecalledMemory(item.id, item.text_content, item.final_score)
            for item in self._safe(recalled)
        )

    def _is_safe(self, text: str) -> bool:
        assessment = self._guard.assess(text, ContentSource.MEMORY)
        if assessment.action is not GuardAction.QUARANTINE:
            return True
        # Rule and fingerprint only: memory content never reaches telemetry (MON-013).
        log.warning(
            "Recalled memory quarantined before prompt injection",
            rule_id=assessment.rule_id,
            fingerprint=assessment.fingerprint,
        )
        return False

    def _safe(self, recalled: Sequence[Any]) -> list[Any]:
        kept = [item for item in recalled if self._is_safe(item.text_content)]
        if len(kept) < len(recalled):
            log.warning("Recalled memories dropped", dropped=len(recalled) - len(kept))
        return kept

    async def apply_sentiment(
        self, owner: str, sentiment: Mapping[str, Any], message: str | None = None
    ) -> None:
        user_id = normalize_user_id(owner)
        async with self._sessions() as session:
            repository = SqlAlchemyEmotionRepository(session)
            emotion = await repository.get_emotion_state(user_id)
            mutation = build_mutation(
                self._engine,
                emotion,
                sentiment,
                relationship_on=self._relationship,
                mood_on=self._mood,
                appraisal_on=self._appraisal,
                message=message,
            )
            await repository.apply_mutation(user_id, mutation, updated_at=emotion.updated_at)
            await session.commit()

    async def current_emotion(self, owner: str) -> EmotionState | None:
        user_id = normalize_user_id(owner)
        try:
            async with self._sessions() as session:
                await SqlAlchemyUserRepository(session).get_or_create_user(user_id)
                emotion = await SqlAlchemyEmotionRepository(session).get_emotion_state(user_id)
                await session.commit()
        except SQLAlchemyError:
            return None
        return self._as_read(emotion)
