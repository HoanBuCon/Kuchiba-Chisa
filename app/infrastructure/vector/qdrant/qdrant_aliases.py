"""Verified alias promotion and the corpus identity behind the runtime aliases."""

from __future__ import annotations

import re
from typing import Any

from qdrant_client.http.models import (
    CreateAlias,
    CreateAliasOperation,
    DeleteAlias,
    DeleteAliasOperation,
    FieldCondition,
    Filter,
    MatchValue,
)

from app.config.settings import settings
from app.domain.interfaces.corpus_publisher import CorpusPublication
from app.domain.interfaces.lore_corpus_identity import LoreCorpusIdentity
from app.domain.models.corpus_manifest import LoreManifestRow, lore_manifest_checksum
from app.domain.models.corpus_release import CorpusRelease
from app.domain.models.evidence import EvidenceAccess
from app.infrastructure.logging.logger import get_logger
from app.infrastructure.vector.qdrant.qdrant_base import QdrantAdapterBase
from app.infrastructure.vector.qdrant.qdrant_collections import (
    _VERSION_COMPONENT,
    COLLECTION_CHARACTER_LORE,
    COLLECTION_STORY_LORE,
    COLLECTION_WORLD_LORE,
    AliasPromotionCandidate,
    AliasPromotionResult,
    CollectionAliasPromotionError,
    CollectionDimensionMismatchError,
    active_collection_alias,
    versioned_collection_name,
)

log = get_logger(__name__)


class QdrantAliases(QdrantAdapterBase):
    @staticmethod
    def _require_versioned_target(logical_collection: str, target_collection: str) -> None:
        expected_prefix = f"{logical_collection}__"
        if not target_collection.startswith(expected_prefix):
            raise CollectionAliasPromotionError(
                f"Target {target_collection!r} is not a version of {logical_collection!r}"
            )
        version = target_collection.removeprefix(expected_prefix)
        versioned_collection_name(logical_collection, version)

    @staticmethod
    def _valid_lore_acl_filter() -> Filter:
        """Return the accepted ACL-shape union for a publishable lore collection."""
        from qdrant_client.http.models import IsEmptyCondition, PayloadField

        empty_subject = IsEmptyCondition(is_empty=PayloadField(key="access_subject_id"))
        empty_tenant = IsEmptyCondition(is_empty=PayloadField(key="access_tenant_id"))
        empty_channel = IsEmptyCondition(is_empty=PayloadField(key="access_channel_id"))
        return Filter(
            should=[
                Filter(
                    must=[
                        FieldCondition(key="access_scope", match=MatchValue(value="public")),
                        empty_subject,
                        empty_tenant,
                        empty_channel,
                    ]
                ),
                Filter(
                    must=[FieldCondition(key="access_scope", match=MatchValue(value="user"))],
                    must_not=[empty_subject],
                ),
                Filter(
                    must=[FieldCondition(key="access_scope", match=MatchValue(value="tenant"))],
                    must_not=[empty_tenant],
                ),
            ]
        )

    async def active_alias_target(self, logical_collection: str) -> str | None:
        """Return the current physical collection behind a runtime alias, if present."""
        alias_name = active_collection_alias(logical_collection)
        aliases = await self._client.get_aliases()
        for alias in aliases.aliases:
            if alias.alias_name == alias_name:
                return alias.collection_name
        return None

    async def active_lore_corpus_identity(self) -> LoreCorpusIdentity | None:
        """Resolve all managed lore aliases from one authoritative Qdrant snapshot."""
        logical_collections = (
            COLLECTION_CHARACTER_LORE,
            COLLECTION_WORLD_LORE,
            COLLECTION_STORY_LORE,
        )
        aliases = await self._client.get_aliases()
        resolved = {alias.alias_name: alias.collection_name for alias in aliases.aliases}
        targets: list[tuple[str, str]] = []
        for logical in logical_collections:
            target = resolved.get(active_collection_alias(logical))
            prefix = f"{logical}__"
            if target is None or not target.startswith(prefix):
                return None
            version = target.removeprefix(prefix)
            if not _VERSION_COMPONENT.fullmatch(version) or version == "active":
                return None
            targets.append((logical, target))
        return LoreCorpusIdentity(alias_targets=tuple(sorted(targets)))

    async def promote_active_alias(
        self,
        logical_collection: str,
        target_collection: str,
        expected_point_count: int,
        expected_corpus_version: str,
        expected_manifest_checksum: str,
        expected_dimension: int | None = None,
    ) -> AliasPromotionResult:
        """Atomically point a runtime alias at a verified, versioned collection.

        The previous physical collection is retained. This operation never deletes or
        recreates an active collection, so its returned previous target is a rollback
        candidate.
        """
        results = await self.promote_active_aliases(
            {
                logical_collection: AliasPromotionCandidate(
                    target_collection=target_collection,
                    expected_point_count=expected_point_count,
                    expected_corpus_version=expected_corpus_version,
                    expected_manifest_checksum=expected_manifest_checksum,
                )
            },
            expected_dimension=expected_dimension,
        )
        return results[logical_collection]

    async def promote(self, release: CorpusRelease) -> CorpusPublication:
        """Implement the corpus publisher port with a verified atomic alias swap."""
        previous_active_collection = await self.active_alias_target(
            release.logical_collection.value
        )
        if previous_active_collection is None:
            raise CollectionAliasPromotionError(
                "cannot promote a corpus without a retained active rollback target"
            )
        promotion = await self.promote_active_alias(
            logical_collection=release.logical_collection.value,
            target_collection=release.staging_collection,
            expected_point_count=release.vector_count,
            expected_corpus_version=release.corpus_version,
            expected_manifest_checksum=release.vector_manifest_checksum,
        )
        return CorpusPublication(
            previous_active_collection=promotion.previous_collection,
            active_collection=promotion.target_collection,
        )

    async def active_target(self, logical_collection: str) -> str | None:
        """Implement the publisher port's read-only alias inspection."""
        return await self.active_alias_target(logical_collection)

    async def promote_active_aliases(
        self,
        candidates: dict[str, AliasPromotionCandidate],
        *,
        expected_dimension: int | None = None,
    ) -> dict[str, AliasPromotionResult]:
        """Atomically swap one or more aliases after validating every candidate.

        The method performs all validation before the single Qdrant alias update.
        If a candidate is malformed, count-mismatched, or ACL-incomplete, no
        runtime alias changes.  Previous physical collections are retained for
        one-operation rollback through this same method.
        """
        if not candidates:
            raise ValueError("at least one alias promotion candidate is required")

        expected_dim = expected_dimension or settings.QDRANT_EMBEDDING_DIM
        validated_counts: dict[str, int] = {}
        for logical_collection, candidate in candidates.items():
            validated_counts[logical_collection] = await self._validate_promotion_candidate(
                logical_collection=logical_collection,
                target_collection=candidate.target_collection,
                expected_point_count=candidate.expected_point_count,
                expected_dimension=expected_dim,
                expected_corpus_version=candidate.expected_corpus_version,
                expected_manifest_checksum=candidate.expected_manifest_checksum,
            )

        aliases = await self._client.get_aliases()
        active_targets = {alias.alias_name: alias.collection_name for alias in aliases.aliases}
        operations: list[CreateAliasOperation | DeleteAliasOperation] = []
        results: dict[str, AliasPromotionResult] = {}
        for logical_collection, candidate in candidates.items():
            alias_name = active_collection_alias(logical_collection)
            previous_collection = active_targets.get(alias_name)
            actual_count = validated_counts[logical_collection]
            results[logical_collection] = AliasPromotionResult(
                logical_collection=logical_collection,
                alias_name=alias_name,
                target_collection=candidate.target_collection,
                previous_collection=previous_collection,
                expected_point_count=candidate.expected_point_count,
                actual_point_count=actual_count,
            )
            if previous_collection == candidate.target_collection:
                continue
            if previous_collection is not None:
                operations.append(
                    DeleteAliasOperation(delete_alias=DeleteAlias(alias_name=alias_name))
                )
            operations.append(
                CreateAliasOperation(
                    create_alias=CreateAlias(
                        collection_name=candidate.target_collection,
                        alias_name=alias_name,
                    )
                )
            )

        if operations:
            await self._client.update_collection_aliases(change_aliases_operations=operations)
        for result in results.values():
            log.info(
                "Qdrant active alias promoted",
                logical_collection=result.logical_collection,
                alias_name=result.alias_name,
                target_collection=result.target_collection,
                previous_collection=result.previous_collection,
                point_count=result.actual_point_count,
            )
        return results

    async def _validate_promotion_candidate(
        self,
        *,
        logical_collection: str,
        target_collection: str,
        expected_point_count: int,
        expected_dimension: int,
        expected_corpus_version: str | None,
        expected_manifest_checksum: str | None,
    ) -> int:
        if expected_point_count < 0:
            raise ValueError("expected_point_count must be non-negative")
        self._require_versioned_target(logical_collection, target_collection)
        try:
            target_info = await self._client.get_collection(target_collection)
        except Exception as exc:
            raise CollectionAliasPromotionError(
                f"Candidate collection {target_collection!r} is unavailable"
            ) from exc

        actual_dimension = self._dimension_from_collection_info(target_info)
        if actual_dimension != expected_dimension:
            raise CollectionDimensionMismatchError(
                f"Candidate collection {target_collection!r} has dimension {actual_dimension}; "
                f"expected {expected_dimension}"
            )
        if not self._supports_sparse_vectors(target_info):
            raise CollectionAliasPromotionError(
                f"Candidate collection {target_collection!r} has no required sparse BM25 index"
            )
        count_result = await self._client.count(collection_name=target_collection, exact=True)
        actual_point_count = count_result.count
        if actual_point_count != expected_point_count:
            raise CollectionAliasPromotionError(
                f"Candidate collection {target_collection!r} has {actual_point_count} points; "
                f"expected {expected_point_count}"
            )
        valid_acl_count = await self._client.count(
            collection_name=target_collection,
            count_filter=self._valid_lore_acl_filter(),
            exact=True,
        )
        if valid_acl_count.count != expected_point_count:
            raise CollectionAliasPromotionError(
                f"Candidate collection {target_collection!r} has incomplete ACL labels"
            )
        self._validate_manifest_request(
            candidate_version=target_collection.removeprefix(f"{logical_collection}__"),
            expected_corpus_version=expected_corpus_version,
            expected_manifest_checksum=expected_manifest_checksum,
        )
        if expected_manifest_checksum is not None:
            if expected_corpus_version is None:
                raise CollectionAliasPromotionError(
                    "candidate manifest verification requires a corpus version"
                )
            actual_manifest_checksum = await self.staged_lore_manifest_checksum(
                collection=target_collection,
                corpus_version=expected_corpus_version,
                expected_point_count=expected_point_count,
            )
            if actual_manifest_checksum != expected_manifest_checksum.lower():
                raise CollectionAliasPromotionError(
                    f"Candidate collection {target_collection!r} has a manifest checksum mismatch"
                )
        return actual_point_count

    @staticmethod
    def _validate_manifest_request(
        *,
        candidate_version: str,
        expected_corpus_version: str | None,
        expected_manifest_checksum: str | None,
    ) -> None:
        """Require a complete, version-bound checksum request for every promotion."""
        if expected_corpus_version != candidate_version:
            raise CollectionAliasPromotionError(
                "candidate corpus version does not match its physical collection name"
            )
        if (
            expected_manifest_checksum is None
            or re.fullmatch(r"[0-9a-f]{64}", expected_manifest_checksum.lower()) is None
        ):
            raise CollectionAliasPromotionError(
                "candidate manifest checksum must be a SHA-256 hexadecimal digest"
            )

    async def staged_lore_manifest_checksum(
        self,
        *,
        collection: str,
        corpus_version: str,
        expected_point_count: int,
    ) -> str:
        """Hash the actual staged Qdrant records before an alias can be promoted.

        The digest covers immutable point identity, text hash, parent, source,
        corpus version, and ACL. It is calculated from Qdrant rather than a
        caller-provided count so a partially written or wrongly labelled index
        cannot be promoted merely by supplying a matching metadata document.
        """
        rows: list[LoreManifestRow] = []
        offset: Any = None
        while True:
            records, offset = await self._client.scroll(
                collection_name=collection,
                scroll_filter=None,
                limit=256,
                offset=offset,
                with_payload=True,
                with_vectors=False,
            )
            for record in records:
                payload = record.payload
                if not isinstance(payload, dict):
                    raise CollectionAliasPromotionError(
                        f"Candidate collection {collection!r} has a record without payload"
                    )
                rows.append(
                    self._manifest_row(
                        point_id=str(record.id),
                        payload=payload,
                        corpus_version=corpus_version,
                    )
                )
            if offset is None:
                break

        if len(rows) != expected_point_count:
            raise CollectionAliasPromotionError(
                f"Candidate collection {collection!r} has {len(rows)} manifest records; "
                f"expected {expected_point_count}"
            )
        return lore_manifest_checksum(rows)

    @staticmethod
    def _manifest_row(
        *, point_id: str, payload: dict[str, Any], corpus_version: str
    ) -> LoreManifestRow:
        """Validate one payload and return its canonical checksum row."""
        chunk_hash = payload.get("chunk_hash")
        parent_id = payload.get("parent_id")
        source_id = payload.get("source_id")
        payload_version = payload.get("corpus_version")
        if (
            not isinstance(chunk_hash, str)
            or re.fullmatch(r"[0-9a-f]{64}", chunk_hash.lower()) is None
            or not isinstance(parent_id, str)
            or not parent_id
            or not isinstance(source_id, str)
            or not source_id
            or payload_version != corpus_version
        ):
            raise CollectionAliasPromotionError(
                "candidate payload is missing a versioned source, parent, or chunk checksum"
            )
        try:
            access = EvidenceAccess(
                scope=payload.get("access_scope"),
                subject_id=payload.get("access_subject_id"),
                tenant_id=payload.get("access_tenant_id"),
                channel_id=payload.get("access_channel_id"),
            )
        except ValueError as exc:
            raise CollectionAliasPromotionError("candidate payload has invalid ACL labels") from exc
        return LoreManifestRow(
            point_id=point_id,
            chunk_hash=chunk_hash,
            parent_id=parent_id,
            source_id=source_id,
            corpus_version=corpus_version,
            access=access,
        )
