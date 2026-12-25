"""The Qdrant vector store, composed from its provisioning, alias, memory and lore parts."""

from __future__ import annotations

from qdrant_client import AsyncQdrantClient

from app.config.settings import settings
from app.domain.interfaces.vector_store import IVectorStore
from app.domain.services.guardrails import CorpusSafetyGate
from app.infrastructure.logging.logger import get_logger
from app.infrastructure.vector.qdrant.qdrant_aliases import QdrantAliases
from app.infrastructure.vector.qdrant.qdrant_collections import (
    ACTIVE_COLLECTION_ALIASES,
    ALL_COLLECTIONS,
    COLLECTION_CHARACTER_LORE,
    COLLECTION_GUILD_MEMORIES,
    COLLECTION_IMAGE_MEMORIES,
    COLLECTION_MEMORIES,
    COLLECTION_STORY_LORE,
    COLLECTION_WORLD_LORE,
    MEMORY_SCROLL_PAGE,
    AliasPromotionCandidate,
    AliasPromotionResult,
    CollectionAliasPromotionError,
    CollectionDimensionMismatchError,
    CollectionReadiness,
    QdrantCollectionLifecycleError,
    active_collection_alias,
    versioned_collection_name,
)
from app.infrastructure.vector.qdrant.qdrant_lore import QdrantLore
from app.infrastructure.vector.qdrant.qdrant_memories import QdrantMemories
from app.infrastructure.vector.qdrant.qdrant_provisioning import QdrantProvisioning
from app.infrastructure.vector.qdrant.sparse_encoder import SparseTextEncoder

__all__ = [
    "ACTIVE_COLLECTION_ALIASES",
    "ALL_COLLECTIONS",
    "COLLECTION_CHARACTER_LORE",
    "COLLECTION_GUILD_MEMORIES",
    "COLLECTION_IMAGE_MEMORIES",
    "COLLECTION_MEMORIES",
    "COLLECTION_STORY_LORE",
    "COLLECTION_WORLD_LORE",
    "MEMORY_SCROLL_PAGE",
    "AliasPromotionCandidate",
    "AliasPromotionResult",
    "CollectionAliasPromotionError",
    "CollectionDimensionMismatchError",
    "CollectionReadiness",
    "QdrantCollectionLifecycleError",
    "QdrantService",
    "active_collection_alias",
    "get_qdrant_client",
    "qdrant_service",
    "versioned_collection_name",
]

log = get_logger(__name__)


_qdrant_client: AsyncQdrantClient | None = None


def get_qdrant_client() -> AsyncQdrantClient:
    global _qdrant_client
    if _qdrant_client is None:
        _qdrant_client = AsyncQdrantClient(
            url=settings.QDRANT_URL,
            api_key=settings.QDRANT_API_KEY,
            timeout=30,
        )
    return _qdrant_client


class QdrantService(
    QdrantProvisioning,
    QdrantAliases,
    QdrantMemories,
    QdrantLore,
    IVectorStore,
):
    """
    Async Qdrant service for all vector operations.
    CRITICAL: All searches enforce user_id filtering for strict user isolation.
    """

    def __init__(
        self,
        client: AsyncQdrantClient | None = None,
        corpus_safety_gate: CorpusSafetyGate | None = None,
    ) -> None:
        self._client = client or get_qdrant_client()
        self._sparse_encoder = SparseTextEncoder()
        self._corpus_safety_gate = corpus_safety_gate or CorpusSafetyGate()

    async def disconnect(self) -> None:
        await self._client.close()
        log.info("Qdrant client disconnected")


qdrant_service = QdrantService()
