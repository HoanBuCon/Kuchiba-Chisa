"""Port for the anti-automation challenge that guards abuse-prone endpoints (IAM, SEC)."""

from __future__ import annotations

from typing import Protocol


class IHumanCheck(Protocol):
    @property
    def enforced(self) -> bool:
        """False for the no-op check, so callers can skip work that only feeds verification."""
        ...

    async def verify(self, token: str | None, remote_ip: str | None) -> bool:
        """True only when the challenge token proves a human. Never raises; unknown means False."""
        ...
