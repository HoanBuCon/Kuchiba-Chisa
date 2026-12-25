"""Stable lore collection routing vocabulary shared by ingestion and retrieval."""

from __future__ import annotations

from enum import StrEnum


class LoreCollection(StrEnum):
    """The three logical lore indexes defined by the SRS."""

    CHARACTER = "character_lore"
    WORLD = "world_lore"
    STORY = "story_lore"
