"""Turns user-attached images into a short text description for one turn (CH-001)."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from app.domain.interfaces.llm_provider import LLMCallBudget


class ImageDescriptionError(RuntimeError):
    """No image could be read or described; the turn continues without them."""


class IImageDescriber(Protocol):
    async def describe(self, images: Sequence[str], budget: LLMCallBudget) -> str:
        """Returns untrusted description text; never persisted by the caller."""
        ...
