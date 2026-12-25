"""Add the parent owner a Discord Private scope inherits memory consent from.

Additive and nullable, without backfill: Private memory stored earlier is filed under the guild
owner. Downgrading drops the links, so Private scopes return to the member default.

Reversibility: conditional - discards consent links, so Private scopes use the member default.
Revision ID: d8f2a4c6e1b3
Revises: c5e7a9b1d3f6
Create Date: 2026-12-25
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d8f2a4c6e1b3"
down_revision: str | None = "c5e7a9b1d3f6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users", sa.Column("consent_parent_id", postgresql.UUID(as_uuid=True), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("users", "consent_parent_id")
