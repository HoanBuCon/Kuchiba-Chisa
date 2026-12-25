"""Keep memory text in Postgres so the Qdrant index can be rebuilt (MEM-011).

Additive and nullable: rows written before this revision have no text and are not rebuilt.

Reversibility: conditional - discards memory text, so those rows can no longer be re-indexed.
Revision ID: c5b19e07d3a2
Revises: a7d2e5c91b48
Create Date: 2026-12-03
"""

import sqlalchemy as sa
from alembic import op

revision = "c5b19e07d3a2"
down_revision = "a7d2e5c91b48"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("memory_metadata", sa.Column("content", sa.Text(), nullable=True))
    op.add_column(
        "memory_metadata", sa.Column("conversation_id", sa.String(length=255), nullable=True)
    )
    op.add_column("memory_metadata", sa.Column("expires_at", sa.BigInteger(), nullable=True))


def downgrade() -> None:
    op.drop_column("memory_metadata", "expires_at")
    op.drop_column("memory_metadata", "conversation_id")
    op.drop_column("memory_metadata", "content")
