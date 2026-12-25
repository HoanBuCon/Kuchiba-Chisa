"""Collection creation, payload indexes and read-only readiness checks."""

from __future__ import annotations

from qdrant_client.http.exceptions import UnexpectedResponse
from qdrant_client.http.models import (
    Distance,
    HnswConfigDiff,
    Modifier,
    OptimizersConfigDiff,
    PayloadSchemaType,
    SparseVectorParams,
    VectorParams,
)

from app.config.settings import settings
from app.infrastructure.logging.logger import get_logger
from app.infrastructure.vector.qdrant.qdrant_base import QdrantAdapterBase
from app.infrastructure.vector.qdrant.qdrant_collections import (
    ALL_COLLECTIONS,
    COLLECTION_CHARACTER_LORE,
    COLLECTION_GUILD_MEMORIES,
    COLLECTION_IMAGE_MEMORIES,
    COLLECTION_MEMORIES,
    COLLECTION_STORY_LORE,
    COLLECTION_WORLD_LORE,
    CollectionDimensionMismatchError,
    CollectionReadiness,
    QdrantCollectionLifecycleError,
    active_collection_alias,
    versioned_collection_name,
)

log = get_logger(__name__)


class QdrantProvisioning(QdrantAdapterBase):
    async def health_check(self, *, require_active_collections: bool = False) -> bool:
        try:
            await self._client.get_collections()
            if not require_active_collections:
                return True
            readiness = await self.validate_active_collections()
            return all(result.ready for result in readiness.values())
        except Exception as e:  # noqa: BLE001 - a probe reports unhealthy, never raises
            log.error("Qdrant health check failed", error_type=type(e).__name__)
            return False

    async def collection_exists(self, name: str) -> bool:
        try:
            await self._client.get_collection(self._active_collection_name(name))
            return True
        except Exception:  # noqa: BLE001 - any failure means not usable
            return False

    async def validate_active_collections(
        self, expected_dimension: int | None = None
    ) -> dict[str, CollectionReadiness]:
        """Validate runtime aliases without creating, deleting, or modifying collections."""
        expected = expected_dimension or settings.QDRANT_EMBEDDING_DIM
        readiness: dict[str, CollectionReadiness] = {}
        for logical_collection in ALL_COLLECTIONS:
            active_name = active_collection_alias(logical_collection)
            try:
                info = await self._client.get_collection(active_name)
            except Exception as exc:  # noqa: BLE001 - reported as not ready
                readiness[logical_collection] = CollectionReadiness(
                    logical_collection=logical_collection,
                    active_name=active_name,
                    expected_dimension=expected,
                    actual_dimension=None,
                    ready=False,
                    reason=f"active alias unavailable: {type(exc).__name__}",
                )
                continue

            actual = self._dimension_from_collection_info(info)
            if actual != expected:
                readiness[logical_collection] = CollectionReadiness(
                    logical_collection=logical_collection,
                    active_name=active_name,
                    expected_dimension=expected,
                    actual_dimension=actual,
                    ready=False,
                    reason="vector dimension mismatch",
                )
                continue

            readiness[logical_collection] = CollectionReadiness(
                logical_collection=logical_collection,
                active_name=active_name,
                expected_dimension=expected,
                actual_dimension=actual,
                ready=True,
            )
        return readiness

    async def create_collection(
        self,
        name: str,
        vector_size: int,
        distance: Distance = Distance.COSINE,
    ) -> None:
        try:
            info = await self._client.get_collection(name)
        except UnexpectedResponse as exc:
            if exc.status_code != 404:
                raise QdrantCollectionLifecycleError(
                    f"Unable to inspect collection {name!r} before creation"
                ) from exc
        else:
            existing_dim = self._dimension_from_collection_info(info)
            if existing_dim != vector_size:
                raise CollectionDimensionMismatchError(
                    f"Collection {name!r} has dimension {existing_dim}; expected {vector_size}. "
                    "Create a versioned collection and promote its alias explicitly."
                )
            log.info("Collection already exists with correct dimensions, skipping", collection=name)
            return

        lore_collection = self._is_lore_collection(name)
        vectors_config: VectorParams | dict[str, VectorParams]
        vectors_config = (
            {"dense": VectorParams(size=vector_size, distance=distance, on_disk=True)}
            if lore_collection
            else VectorParams(size=vector_size, distance=distance, on_disk=True)
        )
        await self._client.create_collection(
            collection_name=name,
            vectors_config=vectors_config,
            sparse_vectors_config=(
                {"bm25": SparseVectorParams(modifier=Modifier.IDF)} if lore_collection else None
            ),
            hnsw_config=HnswConfigDiff(on_disk=True),
            optimizers_config=OptimizersConfigDiff(indexing_threshold=20000),
            on_disk_payload=True,
        )
        log.info("Qdrant collection created", collection=name, size=vector_size)

        # Optimize payload indexes for Entity-Centric Retrieval
        if lore_collection:
            try:
                for field in [
                    "entities",
                    "region",
                    "faction",
                    "canonical_name",
                    "access_scope",
                    "access_subject_id",
                    "access_tenant_id",
                    "access_channel_id",
                ]:
                    await self._client.create_payload_index(
                        collection_name=name,
                        field_name=field,
                        field_schema=PayloadSchemaType.KEYWORD,
                        wait=True,
                    )
                log.info("Qdrant payload indexes created", collection=name)
            except Exception as e:  # noqa: BLE001 - the collection stays usable without indexes
                log.error(
                    "Failed to create payload indexes",
                    collection=name,
                    error_type=type(e).__name__,
                )

    async def prepare_versioned_collection(
        self,
        logical_collection: str,
        version: str,
        vector_size: int,
    ) -> str:
        """Create a new physical collection; it is not active until alias promotion succeeds."""
        target_collection = versioned_collection_name(logical_collection, version)
        await self.create_collection(target_collection, vector_size=vector_size)
        return target_collection

    async def ensure_payload_indexes(self) -> None:
        """Ensure keyword indexes for fast entity and metadata filtering."""
        keyword = PayloadSchemaType.KEYWORD
        for col in (COLLECTION_CHARACTER_LORE, COLLECTION_WORLD_LORE, COLLECTION_STORY_LORE):
            if await self.collection_exists(col):
                for field in ("entities", "region", "faction", "canonical_name"):
                    await self._ensure_payload_index(col, field, keyword)

        # user_id and conversation_id indexes keep isolation filters fast.
        if await self.collection_exists(COLLECTION_MEMORIES):
            for field in ("user_id", "conversation_id", "memory_type"):
                await self._ensure_payload_index(COLLECTION_MEMORIES, field, keyword)

        if await self.collection_exists(COLLECTION_GUILD_MEMORIES):
            for field in ("guild_id", "channel_id", "memory_type"):
                await self._ensure_payload_index(COLLECTION_GUILD_MEMORIES, field, keyword)
            await self._ensure_payload_index(
                COLLECTION_GUILD_MEMORIES, "expires_at", PayloadSchemaType.INTEGER
            )

        if await self.collection_exists(COLLECTION_IMAGE_MEMORIES):
            for field in ("user_id", "guild_id", "image_id", "tags"):
                await self._ensure_payload_index(COLLECTION_IMAGE_MEMORIES, field, keyword)
            await self._ensure_payload_index(
                COLLECTION_IMAGE_MEMORIES, "created_at", PayloadSchemaType.INTEGER
            )
        log.info("Qdrant payload indexes ensured across all collections ✓")

    async def _ensure_payload_index(
        self, collection: str, field: str, schema: PayloadSchemaType
    ) -> None:
        active_collection = self._active_collection_name(collection)
        try:
            await self._client.create_payload_index(
                collection_name=active_collection,
                field_name=field,
                field_schema=schema,
                wait=False,
            )
        except Exception as exc:  # noqa: BLE001 - an index only speeds up filters
            log.debug(
                "Qdrant payload index already exists or could not be created",
                collection=active_collection,
                field=field,
                error_type=type(exc).__name__,
            )

    async def initialize_all_collections(self) -> None:
        """
        Legacy explicit provisioning helper.

        It is intentionally not called by application startup. Production collection
        changes must use prepare_versioned_collection() and promote_active_alias().
        """
        dim = settings.QDRANT_EMBEDDING_DIM
        for collection in ALL_COLLECTIONS:
            await self.create_collection(collection, vector_size=dim)
        await self.ensure_payload_indexes()
        log.info("All Qdrant collections initialized", count=len(ALL_COLLECTIONS))
