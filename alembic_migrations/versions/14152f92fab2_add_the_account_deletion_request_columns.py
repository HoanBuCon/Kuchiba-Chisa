"""Add the columns and token purpose behind a pending account deletion (SEC-DATA-002, IAM-010).

The columns are nullable without a default, so no row is rewritten. The unique constraint and the
replaced check constraint lock accounts and account_tokens while they are built.

Reversibility: conditional - downgrade drops both columns and the cancel tokens; pending deletions
are lost.
Revision ID: 14152f92fab2
Revises: 5ae9214cd240
Create Date: 2026-12-26 05:05:08.454444
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "14152f92fab2"
down_revision: str | None = "5ae9214cd240"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PURPOSE_CONSTRAINT = "ck_account_tokens_purpose"
TICKET_CONSTRAINT = "uq_accounts_deletion_ticket"


def upgrade() -> None:
    op.add_column(
        "accounts", sa.Column("deletion_requested_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "accounts", sa.Column("deletion_ticket", postgresql.UUID(as_uuid=True), nullable=True)
    )
    op.create_unique_constraint(TICKET_CONSTRAINT, "accounts", ["deletion_ticket"])
    _restrict_token_purpose("'verify_email', 'password_reset', 'deletion_cancel'")


def downgrade() -> None:
    op.execute("DELETE FROM account_tokens WHERE purpose = 'deletion_cancel'")
    _restrict_token_purpose("'verify_email', 'password_reset'")
    op.drop_constraint(TICKET_CONSTRAINT, "accounts", type_="unique")
    op.drop_column("accounts", "deletion_ticket")
    op.drop_column("accounts", "deletion_requested_at")


def _restrict_token_purpose(allowed: str) -> None:
    op.drop_constraint(op.f(PURPOSE_CONSTRAINT), "account_tokens", type_="check")
    op.create_check_constraint(
        op.f(PURPOSE_CONSTRAINT), "account_tokens", f"purpose IN ({allowed})"
    )
