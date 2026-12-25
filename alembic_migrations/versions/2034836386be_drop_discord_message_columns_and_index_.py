"""Drop the unwritten Discord message columns and index the guild id (contract step).

Run only once every bot is on a release that no longer writes the columns (b4d6f8a0c2e5). The
text still held in old rows is destroyed, so take a backup first. The index serves guild erasure;
both changes lock discord_interactions briefly.

Reversibility: conditional - downgrade re-adds both columns nullable, their data is not restored.
Revision ID: 2034836386be
Revises: d8f2a4c6e1b3
Create Date: 2026-12-25 13:19:14.515498
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2034836386be"
down_revision: str | None = "d8f2a4c6e1b3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "discord_interactions"
GUILD_INDEX = "idx_discord_interactions_guild_id"
MESSAGE_COLUMNS = ("user_message", "assistant_message")


def upgrade() -> None:
    op.create_index(GUILD_INDEX, TABLE, ["discord_guild_id"])
    for column in MESSAGE_COLUMNS:
        op.drop_column(TABLE, column)


def downgrade() -> None:
    for column in MESSAGE_COLUMNS:
        op.add_column(TABLE, sa.Column(column, sa.Text(), nullable=True))
    op.drop_index(GUILD_INDEX, table_name=TABLE)
