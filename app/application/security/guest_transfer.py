"""Moves a guest's threads into an account after the person agreed (IAM-008)."""

from __future__ import annotations

from app.application.security.memory_subject import memory_subject
from app.domain.interfaces.threads import IGuestThreadTransfer
from app.domain.value_objects.principal import PrincipalContext


class GuestTransferDeniedError(Exception):
    """The credentials do not prove an account plus a guest web session."""


class GuestThreadTransferService:
    def __init__(self, transfer: IGuestThreadTransfer) -> None:
        self._transfer = transfer

    async def transfer(self, account: PrincipalContext, guest: PrincipalContext) -> int:
        """Both principals must come from verified tokens; returns how many threads moved."""
        if account.authentication != "account":
            raise GuestTransferDeniedError
        is_web_guest = guest.authentication == "anonymous" and guest.source == "web"
        if not is_web_guest or guest.kind != "user":
            raise GuestTransferDeniedError
        return await self._transfer.move_guest_threads(
            memory_subject(guest), memory_subject(account)
        )
