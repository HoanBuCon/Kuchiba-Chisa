"""Mark guest threads so the retention job can find them (SEC-DATA-003).

Additive only. A guest's owner key is a hash of its session id, so nothing but a stored marker
tells a guest thread from a member's. Existing rows are backfilled narrowly: only web threads
whose owner is neither an account nor a user row become guest threads. Any doubt leaves a
thread unmarked, and the retention job never deletes an unmarked thread. The downgrade only
drops the marker.

Reversibility: conditional - a re-upgrade re-derives guest markers and may mark fewer threads.
Revision ID: a7d3f1c58e29
Revises: e8a4c2d61f07
Create Date: 2026-12-07
"""

import sqlalchemy as sa
from alembic import op

revision = "a7d3f1c58e29"
down_revision = "e8a4c2d61f07"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "threads",
        sa.Column("is_guest", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.execute(
        """
        UPDATE threads SET is_guest = true
        WHERE channel = 'web'
          AND NOT EXISTS (SELECT 1 FROM accounts WHERE accounts.id::text = threads.owner_principal)
          AND NOT EXISTS (SELECT 1 FROM users WHERE users.id::text = threads.owner_principal)
        """
    )
    op.create_index(
        "ix_threads_guest_created",
        "threads",
        ["created_at"],
        postgresql_where=sa.text("is_guest"),
    )


def downgrade() -> None:
    op.drop_index("ix_threads_guest_created", table_name="threads")
    op.drop_column("threads", "is_guest")
