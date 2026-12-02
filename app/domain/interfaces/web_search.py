"""Port for on-demand web search; results are third-party text, never canon (KNW-008)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class WebSearchHit:
    url: str
    title: str
    snippet: str


class IWebSearch(Protocol):
    async def search(self, query: str, limit: int) -> tuple[WebSearchHit, ...]:
        """At most `limit` hits whose URLs already passed the destination policy."""
        ...
