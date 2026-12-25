"""Managed collection names, alias naming and lifecycle types."""

from __future__ import annotations

import re
from dataclasses import dataclass

COLLECTION_CHARACTER_LORE = "character_lore"
COLLECTION_WORLD_LORE = "world_lore"
COLLECTION_STORY_LORE = "story_lore"
COLLECTION_MEMORIES = "memories"
COLLECTION_GUILD_MEMORIES = "guild_memories"
COLLECTION_IMAGE_MEMORIES = "image_memories"
MEMORY_SCROLL_PAGE = 256

ALL_COLLECTIONS = [
    COLLECTION_CHARACTER_LORE,
    COLLECTION_WORLD_LORE,
    COLLECTION_STORY_LORE,
    COLLECTION_MEMORIES,
    COLLECTION_GUILD_MEMORIES,
    COLLECTION_IMAGE_MEMORIES,
]

ACTIVE_COLLECTION_ALIASES = {collection: f"{collection}__active" for collection in ALL_COLLECTIONS}
_VERSION_COMPONENT = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


class QdrantCollectionLifecycleError(RuntimeError):
    """Base error for a safe, explicit Qdrant collection lifecycle operation."""


class CollectionDimensionMismatchError(QdrantCollectionLifecycleError):
    """Raised instead of replacing a collection with an incompatible vector size."""


class CollectionAliasPromotionError(QdrantCollectionLifecycleError):
    """Raised when a candidate collection cannot safely become active."""


@dataclass(frozen=True)
class CollectionReadiness:
    logical_collection: str
    active_name: str
    expected_dimension: int
    actual_dimension: int | None
    ready: bool
    reason: str | None = None


@dataclass(frozen=True)
class AliasPromotionResult:
    logical_collection: str
    alias_name: str
    target_collection: str
    previous_collection: str | None
    expected_point_count: int
    actual_point_count: int


@dataclass(frozen=True)
class AliasPromotionCandidate:
    """One independently verified physical corpus candidate for an alias swap."""

    target_collection: str
    expected_point_count: int
    expected_corpus_version: str | None = None
    expected_manifest_checksum: str | None = None


def active_collection_alias(collection: str) -> str:
    """Return the only runtime-readable alias for a managed logical collection."""
    try:
        return ACTIVE_COLLECTION_ALIASES[collection]
    except KeyError as exc:
        raise ValueError(f"Unknown managed Qdrant collection: {collection}") from exc


def versioned_collection_name(collection: str, version: str) -> str:
    """Build a constrained physical collection name from a logical collection and version."""
    if collection not in ACTIVE_COLLECTION_ALIASES:
        raise ValueError(f"Unknown managed Qdrant collection: {collection}")
    if not _VERSION_COMPONENT.fullmatch(version):
        raise ValueError("Qdrant collection version must match [a-z0-9][a-z0-9_-]{0,63}")
    return f"{collection}__{version}"
