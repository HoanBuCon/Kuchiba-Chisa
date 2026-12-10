"""Port that rations paid web searches per person, guild and system-wide (ADV-013)."""

from __future__ import annotations

from enum import StrEnum
from typing import Protocol


class WebBudgetVerdict(StrEnum):
    ALLOWED = "allowed"
    SUBJECT = "budget_subject"
    GUILD = "budget_guild"
    GLOBAL = "budget_global"
    # The counter store could not be read; credits are protected, so the search is refused.
    UNAVAILABLE = "budget_unavailable"


class IWebBudget(Protocol):
    async def reserve(self, owner: str, guild: str | None) -> WebBudgetVerdict:
        """Charges one search against every applicable counter, or charges none and says why."""
        ...
