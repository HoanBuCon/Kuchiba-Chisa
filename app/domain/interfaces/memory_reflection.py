"""Port of the weekly reflection job: what happened with one person since a point in time."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class ReflectionInputs:
    """Short texts only; each store caps its own list, so the prompt stays small."""

    memories: list[str] = field(default_factory=list)
    facts: list[str] = field(default_factory=list)
    thread_summaries: list[str] = field(default_factory=list)

    @property
    def is_empty(self) -> bool:
        return not (self.memories or self.facts or self.thread_summaries)


class IReflectionInputSource(Protocol):
    async def load(self, owner: str, since: int) -> ReflectionInputs:
        """What was remembered, learned and summarized for `owner` at or after epoch `since`."""
        ...
