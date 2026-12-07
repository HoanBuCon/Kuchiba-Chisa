"""Parent section text for small-to-big expansion, read from the lore parent store (ADV-011)."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager

from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.database.repositories.lore_parent import LoreParentRepository

SessionFactory = Callable[[], AbstractAsyncContextManager[AsyncSession]]


class PostgresParentTextSource:
    def __init__(self, session_factory: SessionFactory) -> None:
        self._session_factory = session_factory

    async def texts(self, parent_ids: Sequence[str]) -> Mapping[str, str]:
        ids = [parsed for parsed in map(_parse, parent_ids) if parsed is not None]
        if not ids:
            return {}
        async with self._session_factory() as session:
            parents = await LoreParentRepository(session).get_parents_batch(ids)
        # Only public parents expand a chunk: the chunk's own ACL was checked, the parent's is not.
        return {str(p.id): p.markdown for p in parents if p.access.scope == "public"}


def _parse(value: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(value)
    except ValueError:
        return None
