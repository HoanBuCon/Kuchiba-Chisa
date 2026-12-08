"""Port for v2 threads and their turns (CONV-001, CONV-004)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Protocol
from uuid import UUID

from app.domain.models.thread import ChatMode, Thread, ThreadSummary, TurnRecord


class IThreadStore(Protocol):
    async def create(
        self, owner: str, channel: str, mode: ChatMode, *, is_guest: bool = False
    ) -> Thread:
        """`is_guest` marks the thread for the guest retention job (SEC-DATA-003)."""
        ...

    async def get_or_create(
        self, thread_id: UUID, owner: str, channel: str, mode: ChatMode, *, is_guest: bool = False
    ) -> Thread:
        """Racing first messages of a channel end up in the same thread."""
        ...

    async def get(self, thread_id: UUID, owner: str) -> Thread | None:
        """A thread of another owner reads as missing, so its existence does not leak."""
        ...

    async def list_for(self, owner: str, limit: int) -> list[Thread]: ...

    async def update(
        self, thread_id: UUID, owner: str, *, title: str | None, mode: ChatMode | None
    ) -> Thread | None: ...

    async def delete(self, thread_id: UUID, owner: str) -> bool: ...

    async def find_turn(self, thread_id: UUID, turn_id: UUID) -> TurnRecord | None: ...

    async def save_turn(self, record: TurnRecord) -> bool:
        """False when a racing retry stored this turn first."""
        ...

    async def recent_turns(
        self, thread_id: UUID, limit: int, *, after_turn: UUID | None = None
    ) -> list[TurnRecord]:
        """The newest `limit` turns, oldest first; with `after_turn`, only those stored after it.

        An `after_turn` that no longer exists is ignored, so a lost marker keeps the history.
        """
        ...


class IGuestThreadTransfer(Protocol):
    async def move_guest_threads(self, guest_owner: str, account_owner: str) -> int:
        """Re-owns the guest's web threads to the account and clears the guest flag (IAM-008).

        Idempotent: threads already moved no longer match, so a repeat call returns 0.
        """
        ...


class IThreadSummaryStore(Protocol):
    async def get(self, thread_id: UUID) -> ThreadSummary | None: ...

    async def save(
        self,
        thread_id: UUID,
        summary: str,
        covered_turn_id: UUID,
        *,
        expected_version: int | None,
    ) -> bool:
        """Writes version + 1 only if the stored version is still `expected_version`.

        `None` means no summary exists yet. False means another writer won, and nothing changed.
        """
        ...


class ITurnCommit(Protocol):
    async def commit(
        self,
        record: TurnRecord,
        owner: str,
        sentiment: Mapping[str, Any],
        *,
        remember: bool = False,
        summary_version: int | None = None,
    ) -> bool:
        """One transaction for the turn, its emotion and, on request, its memory and summary jobs.

        `summary_version` is the version of the summary now stored (0 for none); setting it queues
        one summary job for that version, however many turns ask for it.

        False when a racing retry stored the turn first; then nothing else is written.
        """
        ...


class ITurnLock(Protocol):
    async def acquire(self, thread_id: UUID) -> str | None:
        """A token while this thread has no turn running, else None (MODE-005)."""
        ...

    async def release(self, thread_id: UUID, token: str) -> None: ...


class IChannelModeCeilings(Protocol):
    """Per (guild, channel) cap a guild admin sets; it only ever narrows the mode (MODE-009)."""

    async def get(self, guild_id: str, channel_id: str) -> ChatMode | None: ...

    async def put(self, guild_id: str, channel_id: str, ceiling: ChatMode) -> None: ...
