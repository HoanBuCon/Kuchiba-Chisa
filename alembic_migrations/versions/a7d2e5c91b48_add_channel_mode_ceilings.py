"""Add the per-channel mode ceiling table (MODE-009).

Additive only; a channel without a row has no ceiling.

Reversibility: conditional - discards the configured channel mode ceilings.
Revision ID: a7d2e5c91b48
Revises: f4c8a1d7b350
Create Date: 2026-12-03
"""

import sqlalchemy as sa
from alembic import op

revision = "a7d2e5c91b48"
down_revision = "f4c8a1d7b350"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "channel_mode_ceilings",
        sa.Column("guild_id", sa.String(length=255), nullable=False),
        sa.Column("channel_id", sa.String(length=255), nullable=False),
        sa.Column("ceiling", sa.String(length=32), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("guild_id", "channel_id"),
    )


def downgrade() -> None:
    op.drop_table("channel_mode_ceilings")
