"""Lore points: ACL-filtered hybrid search."""

from __future__ import annotations

import asyncio
from typing import Any

from qdrant_client.http.models import FieldCondition, Filter, FilterSelector, MatchValue

from app.domain.ingestion.units import Collection
from app.domain.tuning.rag import RAGTuning
from app.infrastructure.vector.qdrant.qdrant_base import QdrantAdapterBase
from app.infrastructure.vector.qdrant.sparse_encoder import SparseTextEncoder

# Knowledge releases use their own names, next to the three v1 lore collections.
_RELEASE_COLLECTIONS = frozenset(collection.value for collection in Collection)


class QdrantLore(QdrantAdapterBase):
    _sparse_encoder: SparseTextEncoder

    # Lore is global, so it has no user isolation.
    async def search_lore(
        self,
        collection: str,
        query_vector: list[float],
        query_text: str = "",
        limit: int = 4,
        score_threshold: float = 0.3,
        entities_filter: list[str] | None = None,
        requester_subject_id: str | None = None,
        requester_tenant_id: str | None = None,
        requester_channel_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """
        Search only evidence whose persisted ACL admits the trusted requester.

        Records without an ACL label are intentionally excluded.  This makes a
        partially migrated or malformed corpus unavailable rather than exposing
        it as public lore.
        """
        from qdrant_client.http.models import IsEmptyCondition, MatchAny, PayloadField

        public_access = Filter(
            must=[FieldCondition(key="access_scope", match=MatchValue(value="public"))]
        )
        access_conditions: list[Filter] = [public_access]
        if requester_subject_id:
            access_conditions.append(
                Filter(
                    must=[
                        FieldCondition(key="access_scope", match=MatchValue(value="user")),
                        FieldCondition(
                            key="access_subject_id",
                            match=MatchValue(value=requester_subject_id),
                        ),
                    ]
                )
            )
        if requester_tenant_id:
            tenant_base = [
                FieldCondition(key="access_scope", match=MatchValue(value="tenant")),
                FieldCondition(
                    key="access_tenant_id",
                    match=MatchValue(value=requester_tenant_id),
                ),
            ]
            access_conditions.append(
                Filter(
                    must=[
                        *tenant_base,
                        IsEmptyCondition(is_empty=PayloadField(key="access_channel_id")),
                    ]
                )
            )
            if requester_channel_id:
                access_conditions.append(
                    Filter(
                        must=[
                            *tenant_base,
                            FieldCondition(
                                key="access_channel_id",
                                match=MatchValue(value=requester_channel_id),
                            ),
                        ]
                    )
                )

        access_filter = Filter(should=access_conditions)
        query_filter = access_filter
        if entities_filter:
            query_filter = Filter(
                must=[access_filter],
                should=[FieldCondition(key="entities", match=MatchAny(any=entities_filter))],
            )

        active_collection = self._active_collection_name(collection)
        try:
            info = await self._client.get_collection(active_collection)
            hybrid_enabled = bool(query_text.strip()) and self._supports_sparse_vectors(info)
        except Exception:  # noqa: BLE001 - degrades to dense-only search
            hybrid_enabled = False

        results = await self._search_lore_candidates(
            collection_name=active_collection,
            query_vector=query_vector,
            query_text=query_text,
            query_filter=query_filter,
            limit=limit,
            score_threshold=score_threshold,
            hybrid_enabled=hybrid_enabled,
        )

        if not results and entities_filter:
            results = await self._search_lore_candidates(
                collection_name=active_collection,
                query_vector=query_vector,
                query_text=query_text,
                query_filter=access_filter,
                limit=limit,
                score_threshold=score_threshold,
                hybrid_enabled=hybrid_enabled,
            )
        return results

    async def delete_user_scoped_lore(self, subject_id: str) -> None:
        """Every physical collection, not only the active aliases: a rollback must not revive it."""
        private = Filter(
            must=[
                FieldCondition(key="access_scope", match=MatchValue(value="user")),
                FieldCondition(key="access_subject_id", match=MatchValue(value=subject_id)),
            ]
        )
        existing = await self._client.get_collections()
        for name in (collection.name for collection in existing.collections):
            if self._is_lore_collection(name) or name.split("__", 1)[0] in _RELEASE_COLLECTIONS:
                await self._client.delete(
                    collection_name=name,
                    points_selector=FilterSelector(filter=private),
                    wait=True,
                )

    async def _search_lore_candidates(
        self,
        *,
        collection_name: str,
        query_vector: list[float],
        query_text: str,
        query_filter: Filter | None,
        limit: int,
        score_threshold: float,
        hybrid_enabled: bool,
    ) -> list[dict[str, Any]]:
        if not hybrid_enabled:
            results = await self._dense_query(
                collection_name, query_vector, query_filter, limit, score_threshold
            )
            return [
                {
                    "id": result.id,
                    "score": result.score,
                    "payload": result.payload or {},
                    "retrieval_mode": "dense_legacy",
                }
                for result in results
            ]

        dense_task = asyncio.create_task(
            asyncio.wait_for(
                self._client.query_points(
                    collection_name=collection_name,
                    query=query_vector,
                    using="dense",
                    query_filter=query_filter,
                    limit=limit * RAGTuning.HYBRID_CANDIDATE_MULTIPLIER,
                    with_payload=True,
                    score_threshold=score_threshold,
                ),
                timeout=RAGTuning.HYBRID_RETRIEVAL_TIMEOUT_SECONDS,
            )
        )
        sparse_task = asyncio.create_task(
            asyncio.wait_for(
                self._client.query_points(
                    collection_name=collection_name,
                    query=self._sparse_encoder.encode(query_text),
                    using="bm25",
                    query_filter=query_filter,
                    limit=limit * RAGTuning.HYBRID_CANDIDATE_MULTIPLIER,
                    with_payload=True,
                ),
                timeout=RAGTuning.HYBRID_RETRIEVAL_TIMEOUT_SECONDS,
            )
        )
        dense_result, sparse_result = await asyncio.gather(
            dense_task, sparse_task, return_exceptions=True
        )
        dense_points = (
            getattr(dense_result, "points", []) if not isinstance(dense_result, Exception) else []
        )
        sparse_points = (
            getattr(sparse_result, "points", []) if not isinstance(sparse_result, Exception) else []
        )
        if not dense_points and not sparse_points:
            if isinstance(dense_result, Exception) and isinstance(sparse_result, Exception):
                raise RuntimeError("dense and sparse lore retrieval both failed") from dense_result
            return []
        mode = "hybrid_rrf"
        if isinstance(dense_result, Exception):
            mode = "sparse_degraded"
        elif isinstance(sparse_result, Exception):
            mode = "dense_degraded"
        return self._calibrated_rrf(dense_points, sparse_points, limit=limit, mode=mode)

    @staticmethod
    def _calibrated_rrf(
        dense_points: list[Any], sparse_points: list[Any], *, limit: int, mode: str
    ) -> list[dict[str, Any]]:
        """Fuse independently ranked dense and BM25 lists with calibrated reciprocal rank."""

        combined: dict[str, dict[str, Any]] = {}
        for source, weight, points in (
            ("dense", RAGTuning.HYBRID_DENSE_WEIGHT, dense_points),
            ("sparse", RAGTuning.HYBRID_SPARSE_WEIGHT, sparse_points),
        ):
            for rank, point in enumerate(points, start=1):
                point_id = str(point.id)
                candidate = combined.setdefault(
                    point_id,
                    {
                        "id": point.id,
                        "payload": point.payload or {},
                        "score": 0.0,
                        "dense_score": None,
                        "sparse_score": None,
                        "dense_rank": None,
                        "sparse_rank": None,
                    },
                )
                candidate["score"] += weight / (RAGTuning.HYBRID_RRF_K + rank)
                candidate[f"{source}_score"] = float(point.score)
                candidate[f"{source}_rank"] = rank
        ranked = sorted(combined.values(), key=lambda candidate: candidate["score"], reverse=True)
        for candidate in ranked:
            candidate["retrieval_mode"] = mode
        return ranked[:limit]
