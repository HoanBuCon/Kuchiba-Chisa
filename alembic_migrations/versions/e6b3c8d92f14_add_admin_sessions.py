"""Add server-side Admin sessions (SEC-ADM-003).

Additive only: no existing table changes.

Reversibility: conditional - discards admin sessions.
Revision ID: e6b3c8d92f14
Revises: d5a2f7b31c86
Create Date: 2026-12-01
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "e6b3c8d92f14"
down_revision = "d5a2f7b31c86"
branch_labels = None
depends_on = None

DIGEST_LENGTH = 64


def upgrade() -> None:
    op.create_table(
        "admin_sessions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "account_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("accounts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("token_hash", sa.String(DIGEST_LENGTH), nullable=False, unique=True),
        sa.Column("csrf_hash", sa.String(DIGEST_LENGTH), nullable=False),
        sa.Column("authz_ver", sa.Integer(), nullable=False),
        sa.Column("enrollment_only", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_admin_sessions_active_account",
        "admin_sessions",
        ["account_id"],
        postgresql_where=sa.text("revoked_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_admin_sessions_active_account", table_name="admin_sessions")
    op.drop_table("admin_sessions")
