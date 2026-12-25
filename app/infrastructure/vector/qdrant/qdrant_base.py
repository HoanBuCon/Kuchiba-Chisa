"""Client state and helpers shared by the parts of the Qdrant adapter."""

from __future__ import annotations

from typing import Any

from qdrant_client import AsyncQdrantClient
from qdrant_client.http.models import Filter, VectorParams

from app.infrastructure.vector.qdrant.qdrant_collections import (
    ACTIVE_COLLECTION_ALIASES,
    COLLECTION_CHARACTER_LORE,
    COLLECTION_STORY_LORE,
    COLLECTION_WORLD_LORE,
)


class QdrantAdapterBase:
    _client: AsyncQdrantClient

    @staticmethod
    def _dimension_from_collection_info(info: Any) -> int | None:
        vectors_config = info.config.params.vectors
        if isinstance(vectors_config, VectorParams):
            return vectors_config.size
        if isinstance(vectors_config, dict) and vectors_config:
            first_vector = next(iter(vectors_config.values()))
            return getattr(first_vector, "size", None)
        return None

    @staticmethod
    def _active_collection_name(collection: str) -> str:
        return ACTIVE_COLLECTION_ALIASES.get(collection, collection)

    @staticmethod
    def _is_lore_collection(name: str) -> bool:
        logical_name = name.split("__", 1)[0]
        return logical_name in {
            COLLECTION_CHARACTER_LORE,
            COLLECTION_WORLD_LORE,
            COLLECTION_STORY_LORE,
        }

    @staticmethod
    def _supports_sparse_vectors(info: Any) -> bool:
        sparse_config = getattr(info.config.params, "sparse_vectors", None)
        return isinstance(sparse_config, dict) and "bm25" in sparse_config

    async def _dense_query(
        self,
        collection_name: str,
        query_vector: list[float],
        query_filter: Filter | None,
        limit: int,
        score_threshold: float,
    ) -> list[Any]:
        """Query the unnamed dense vector; client 1.20 removed `search` in favour of Query API."""
        response = await self._client.query_points(
            collection_name=collection_name,
            query=query_vector,
            query_filter=query_filter,
            limit=limit,
            score_threshold=score_threshold,
            with_payload=True,
        )
        return list(response.points)
