"""Make discord_interactions.user_message nullable (expand step, SEC-3).

The bot stops writing raw question text (ADR-0006, MEM-007), so NOT NULL must go before the new
bot release starts. The column stays for one release and a later contract migration drops it;
existing rows are left to the retention sweep.

Reversibility: conditional - downgrade is a no-op, so user_message stays nullable.
Revision ID: b4d6f8a0c2e5
Revises: d2b8f4a61e57
Create Date: 2026-12-11
"""

from alembic import op

revision = "b4d6f8a0c2e5"
down_revision = "d2b8f4a61e57"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE discord_interactions ALTER COLUMN user_message DROP NOT NULL")


def downgrade() -> None:
    # Restoring NOT NULL would fail on rows written without text; the old bot copes with NULL.
    pass
