"""A session that records the export's SELECTs and answers with a member who linked Discord."""

from __future__ import annotations

import uuid
from typing import Any
from unittest.mock import AsyncMock, MagicMock

from app.infrastructure.database.repositories.personal_data_export import (
    SqlAlchemyPersonalDataReader,
)

ACCOUNT_ID = uuid.UUID("11111111-2222-3333-4444-555555555555")
DISCORD_ID = "discord-member-1"
GUILD_SCOPES = ("DM", "guild-a", "guild-a:ch:channel-b")

Rows = dict[str, list[list[dict[str, Any]]]]


def recording_session(rows: Rows | None = None, *, linked: bool = True) -> AsyncMock:
    """``rows`` maps a table name to the pages its section query returns, in order."""
    pending = {table: list(pages) for table, pages in (rows or {}).items()}

    async def execute(statement):
        table = statement.get_final_froms()[0].name
        columns = [column.name for column in statement.selected_columns]
        result = MagicMock()
        if columns == ["provider_subject"]:
            result.scalars.return_value.all.return_value = [DISCORD_ID] if linked else []
        elif columns == ["discord_guild_id"]:
            result.scalars.return_value.all.return_value = list(GUILD_SCOPES)
        else:
            pages = pending.get(table)
            result.mappings.return_value.all.return_value = pages.pop(0) if pages else []
        return result

    session = AsyncMock()
    session.execute.side_effect = execute
    return session


async def recorded_selects(**kwargs: Any) -> list[Any]:
    session = recording_session(**kwargs)
    async for _ in SqlAlchemyPersonalDataReader(session).pages(ACCOUNT_ID):
        pass
    return [call.args[0] for call in session.execute.await_args_list]
