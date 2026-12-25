"""Add the tool call count to thread turns (MODE-006, AGT-006).

Additive only; turns stored before the Agentic lane count zero.

Reversibility: conditional - discards recorded tool call counts.
Revision ID: f4c8a1d7b350
Revises: e6b3c8d92f14
Create Date: 2026-12-01
"""

import sqlalchemy as sa
from alembic import op

revision = "f4c8a1d7b350"
down_revision = "e6b3c8d92f14"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "thread_turns",
        sa.Column("tool_calls", sa.Integer(), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    op.drop_column("thread_turns", "tool_calls")
