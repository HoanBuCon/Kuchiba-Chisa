"""Retryable, auditable user erasure across durable and derived data stores."""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.interfaces.agent_runtime import IAgentCheckpointStore
from app.domain.interfaces.cache_provider import ICacheProvider
from app.domain.interfaces.image_storage import IImageStorageProvider
from app.domain.interfaces.personal_context import IPersonalDataPurge
from app.domain.interfaces.repositories import (
    IConversationRepository,
    IEmotionRepository,
    IErasureJobRepository,
    IUserRepository,
)
from app.domain.interfaces.uow import IUnitOfWork
from app.domain.interfaces.vector_store import IVectorStore
from app.domain.models.privacy import USER_MEMORY_COLLECTIONS
from app.shared.logging import get_logger
from app.shared.utils.user_identity import normalize_user_id, normalize_user_id_str

log = get_logger(__name__)


@dataclass(frozen=True)
class MemoryErasure:
    """What each store acknowledged; ``error_code`` is set when a retry is required."""

    stores: dict[str, str]
    error_code: str | None = None

    @property
    def completed(self) -> bool:
        return self.error_code is None


class ClearUserMemoryUseCase:
    def __init__(
        self,
        uow_factory: Callable[[AsyncSession], IUnitOfWork],
        user_repo_factory: Callable[[AsyncSession], IUserRepository],
        emotion_repo_factory: Callable[[AsyncSession], IEmotionRepository],
        conv_repo_factory: Callable[[AsyncSession], IConversationRepository],
        erasure_repo_factory: Callable[[AsyncSession], IErasureJobRepository],
        vector_store: IVectorStore,
        cache_provider: ICacheProvider | None = None,
        image_storage: IImageStorageProvider | None = None,
        personal_data_factory: Callable[[AsyncSession], IPersonalDataPurge] | None = None,
        checkpoint_store: IAgentCheckpointStore | None = None,
    ) -> None:
        self.uow_factory = uow_factory
        self.user_repo_factory = user_repo_factory
        self.emotion_repo_factory = emotion_repo_factory
        self.conv_repo_factory = conv_repo_factory
        self.erasure_repo_factory = erasure_repo_factory
        self.vector_store = vector_store
        self.cache_provider = cache_provider
        self.image_storage = image_storage
        self.personal_data_factory = personal_data_factory
        self.checkpoint_store = checkpoint_store

    async def execute(self, session: AsyncSession, user_id: str) -> dict[str, Any]:
        erasure_repo = self.erasure_repo_factory(session)
        job = await erasure_repo.create(_subject_hash(normalize_user_id_str(user_id)))
        outcome = await self.erase_stores(session, user_id)
        status = "COMPLETED" if outcome.completed else "RETRY_REQUIRED"
        await erasure_repo.finish(
            job.id, status=status, store_results=outcome.stores, error_code=outcome.error_code
        )
        return {"job_id": str(job.id), "status": status.lower(), "stores": outcome.stores}

    async def erase_stores(self, session: AsyncSession, user_id: str) -> MemoryErasure:
        """The erasure without its record, for a caller that keeps its own."""
        user_uuid = normalize_user_id(user_id)
        canonical_user_id = normalize_user_id_str(user_id)
        results: dict[str, str] = {}
        current_store = "postgres"
        try:
            image_ids = await self.conv_repo_factory(session).get_image_ids_for_user(user_uuid)
            current_store = "redis"
            if self.cache_provider:
                for key in sorted({
                    f"chisa:user:{user_uuid}:state",
                    f"chisa:user:{user_uuid}:summary",
                    f"chisa:user:{canonical_user_id}:state",
                    f"chisa:user:{canonical_user_id}:summary",
                }):
                    await self.cache_provider.delete(key)
            results["redis"] = "acknowledged"

            current_store = "qdrant"
            for collection in USER_MEMORY_COLLECTIONS:
                await self.vector_store.delete_by_user(collection, canonical_user_id)
            results["qdrant"] = "acknowledged"

            current_store = "images"
            if image_ids and self.image_storage is None:
                raise RuntimeError("image storage is required to erase stored image objects")
            if self.image_storage is not None:
                for image_id in image_ids:
                    await self.image_storage.delete_image(image_id)
            results["images"] = "acknowledged"
            results["traces"] = "not_applicable_redacted"

            current_store = "postgres"
            async with self.uow_factory(session):
                if self.personal_data_factory is not None:
                    personal_data = self.personal_data_factory(session)
                    thread_ids = await personal_data.delete_threads(canonical_user_id)
                    # Before the commit: a failed discard rolls back, so a retry still has the ids.
                    current_store = "redis"
                    await self._discard_checkpoints(thread_ids)
                    current_store = "postgres"
                    await personal_data.delete_core_memory(canonical_user_id)
                    await personal_data.delete_facts(canonical_user_id)
                    await personal_data.delete_memory_texts(canonical_user_id)
                await self.conv_repo_factory(session).delete_all_for_user(user_uuid)
                await self.emotion_repo_factory(session).delete_all_for_user(user_uuid)
                await self.user_repo_factory(session).delete_all_for_user(user_uuid)
            results["postgres"] = "acknowledged"
        except Exception as error:
            results["failed_store"] = current_store
            log.warning(
                "Erasure requires retry",
                subject_hash=_subject_hash(canonical_user_id),
                failed_store=current_store,
                error_type=type(error).__name__,
            )
            return MemoryErasure(results, type(error).__name__)
        return MemoryErasure(results)

    async def _discard_checkpoints(self, thread_ids: Sequence[UUID]) -> None:
        if self.checkpoint_store is None:
            return
        for thread_id in thread_ids:
            await self.checkpoint_store.discard(thread_id)


def _subject_hash(canonical_user_id: str) -> str:
    return hashlib.sha256(canonical_user_id.encode()).hexdigest()
