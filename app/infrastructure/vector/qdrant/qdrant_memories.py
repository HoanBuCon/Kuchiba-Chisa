"""User and guild memory points: writes, isolated reads and deletion."""

from __future__ import annotations

import time
from typing import Any

from qdrant_client.http.models import FieldCondition, Filter, MatchValue, PointStruct, Range

from app.domain.entities.memory import MemoryPayload, MemoryTier
from app.domain.interfaces.core_memory_consolidation import EpisodicMemory
from app.infrastructure.logging.logger import get_logger
from app.infrastructure.vector.qdrant.qdrant_base import QdrantAdapterBase
from app.infrastructure.vector.qdrant.qdrant_collections import (
    COLLECTION_MEMORIES,
    MEMORY_SCROLL_PAGE,
)

log = get_logger(__name__)


class QdrantMemories(QdrantAdapterBase):
    async def prune_user_memories(
        self, collection: str, user_id: str, conversation_id: str | None = None, cap: int = 200
    ) -> None:
        """
        VPS Optimization: Enforce a hard cap of 200 LTM entries per conversation/user.
        If exceeded, deletes the lowest importance memories (excluding critical tier).
        """
        must_conditions = [FieldCondition(key="user_id", match=MatchValue(value=str(user_id)))]
        if conversation_id:
            must_conditions.append(
                FieldCondition(key="conversation_id", match=MatchValue(value=str(conversation_id)))
            )

        filter_condition = Filter(must=must_conditions)
        active_collection = self._active_collection_name(collection)
        count_result = await self._client.count(
            collection_name=active_collection, count_filter=filter_condition, exact=True
        )

        if count_result.count > cap:
            num_to_delete = count_result.count - cap
            # Fetch all for the conversation to sort in memory
            points, _ = await self._client.scroll(
                collection_name=active_collection,
                scroll_filter=filter_condition,
                limit=cap + 50,
                with_payload=True,
            )

            # Filter out critical tier
            prunable = [
                p
                for p in points
                if p.payload and p.payload.get("memory_tier") != MemoryTier.CRITICAL.value
            ]
            # Sort by importance ascending (lowest first)
            prunable.sort(key=lambda point: (point.payload or {}).get("importance_score", 1.0))

            if prunable and num_to_delete > 0:
                to_delete = prunable[:num_to_delete]
                # Client 1.20 may type ids as UUID; the vector-store port takes str | int.
                ids_to_delete = [
                    p.id if isinstance(p.id, str | int) else str(p.id) for p in to_delete
                ]
                await self.delete_points(collection, ids_to_delete)
                log.info(
                    "Pruned LTM entries mapping to bounds",
                    user_id=user_id,
                    conversation_id=conversation_id,
                    pruned_count=len(ids_to_delete),
                )

    async def upsert_memory(
        self,
        collection: str,
        point_id: str,
        vector: list[float],
        payload: MemoryPayload,
    ) -> None:
        """
        Upsert a single memory point.
        Payload MUST include 'user_id' and optional 'conversation_id' for isolation enforcement.
        """
        structured = PointStruct(id=point_id, vector=vector, payload=payload.model_dump())
        await self._client.upsert(
            collection_name=self._active_collection_name(collection),
            points=[structured],
            wait=True,
        )

        # Enforce bounds per conversation immediately after insert
        await self.prune_user_memories(
            collection, user_id=payload.user_id, conversation_id=payload.conversation_id, cap=200
        )

    # Memory searches are isolated by user and conversation.
    async def search_by_user(
        self,
        collection: str,
        query_vector: list[float],
        user_id: str,
        conversation_id: str | None = None,
        limit: int = 10,
        score_threshold: float = 0.65,
    ) -> list[dict[str, Any]]:
        """
        CRITICAL: All searches MUST use this method to enforce user/conversation isolation.
        Direct search() calls without user_id filter are not permitted outside of this service.
        """
        must_conditions = [FieldCondition(key="user_id", match=MatchValue(value=str(user_id)))]
        if conversation_id:
            must_conditions.append(
                FieldCondition(key="conversation_id", match=MatchValue(value=str(conversation_id)))
            )

        user_filter = Filter(must=must_conditions)

        results = await self._dense_query(
            self._active_collection_name(collection),
            query_vector,
            user_filter,
            limit,
            score_threshold,
        )

        return [{"id": r.id, "score": r.score, "payload": r.payload or {}} for r in results]

    async def list_user_memories_since(
        self, user_id: str, created_at_from: int, limit: int
    ) -> list[EpisodicMemory]:
        """The oldest `limit` unexpired memories of one user created at or after a timestamp.

        Scroll order is arbitrary, so every match is read and sorted before cutting at the limit;
        a user holds a few hundred memories at most (the per-user cap).
        """
        scroll_filter = Filter(
            must=[
                FieldCondition(key="user_id", match=MatchValue(value=str(user_id))),
                FieldCondition(key="created_at", range=Range(gte=created_at_from)),
            ]
        )
        now = int(time.time())
        memories: list[EpisodicMemory] = []
        offset = None
        while True:
            points, offset = await self._client.scroll(
                collection_name=self._active_collection_name(COLLECTION_MEMORIES),
                scroll_filter=scroll_filter,
                limit=MEMORY_SCROLL_PAGE,
                offset=offset,
                with_payload=True,
            )
            memories += [
                _episodic(point) for point in points if _is_live_memory(point.payload or {}, now)
            ]
            if offset is None:
                break
        return sorted(memories, key=lambda memory: (memory.created_at, memory.id))[:limit]

    async def search_guild_memories(
        self,
        collection: str,
        query_vector: list[float],
        guild_id: str,
        channel_id: str | None = None,
        limit: int = 10,
        score_threshold: float = 0.60,
        exclude_expired: bool = True,
    ) -> list[dict[str, Any]]:
        """
        Searches guild_memories collection scoped by guild_id.
        Optionally excludes memories where expires_at is at or before the current timestamp.
        """
        must_conditions = [FieldCondition(key="guild_id", match=MatchValue(value=str(guild_id)))]

        if exclude_expired:
            now_sec = int(time.time())
            must_not_conditions = [FieldCondition(key="expires_at", range=Range(lte=now_sec))]
            guild_filter = Filter(must=must_conditions, must_not=must_not_conditions)
        else:
            guild_filter = Filter(must=must_conditions)

        results = await self._dense_query(
            self._active_collection_name(collection),
            query_vector,
            guild_filter,
            limit,
            score_threshold,
        )

        return [{"id": r.id, "score": r.score, "payload": r.payload or {}} for r in results]

    async def delete_points(self, collection: str, ids: list[str | int]) -> None:
        from qdrant_client.http.models import PointIdsList

        await self._client.delete(
            collection_name=self._active_collection_name(collection),
            points_selector=PointIdsList(points=ids),
            wait=True,
        )

    async def delete_by_user(self, collection: str, user_id: str) -> None:
        from qdrant_client.http.models import FilterSelector

        user_filter = Filter(must=[FieldCondition(key="user_id", match=MatchValue(value=user_id))])
        await self._client.delete(
            collection_name=self._active_collection_name(collection),
            points_selector=FilterSelector(filter=user_filter),
            wait=True,
        )

    async def delete_by_guild(self, collection: str, guild_id: str) -> None:
        from qdrant_client.http.models import FilterSelector

        guild_filter = Filter(
            must=[FieldCondition(key="guild_id", match=MatchValue(value=str(guild_id)))]
        )
        await self._client.delete(
            collection_name=self._active_collection_name(collection),
            points_selector=FilterSelector(filter=guild_filter),
            wait=True,
        )


def _is_live_memory(payload: dict[str, Any], now: int) -> bool:
    return (
        bool(payload.get("text_content"))
        and payload.get("created_at") is not None
        and (payload.get("expires_at") or now + 1) > now
    )


def _episodic(point: Any) -> EpisodicMemory:
    payload = point.payload
    return EpisodicMemory(str(point.id), str(payload["text_content"]), int(payload["created_at"]))
