"""Add the reunion sitting columns (B4, EMO-009).

Existing rows start with no open sitting, so no one gets a reunion note they did not earn.

Reversibility: conditional - discards open reunion sittings.
Revision ID: d2b8f4a61e57
Revises: c91e4b7a2d63
Create Date: 2026-12-11
"""

import sqlalchemy as sa
from alembic import op

revision = "d2b8f4a61e57"
down_revision = "c91e4b7a2d63"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "emotion_state",
        sa.Column(
            "reunion_absence_hours", sa.Float(), nullable=False, server_default=sa.text("0.0")
        ),
    )
    op.add_column(
        "emotion_state",
        sa.Column("reunion_messages", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )
    op.alter_column("emotion_state", "reunion_absence_hours", server_default=None)
    op.alter_column("emotion_state", "reunion_messages", server_default=None)


def downgrade() -> None:
    op.drop_column("emotion_state", "reunion_messages")
    op.drop_column("emotion_state", "reunion_absence_hours")
