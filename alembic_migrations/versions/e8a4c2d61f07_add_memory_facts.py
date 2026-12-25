"""Add facts with a time of validity (MEM-004).

Additive only. At most one fact per claim is current; history rows stay until user erasure.

Reversibility: conditional - discards all memory facts.
Revision ID: e8a4c2d61f07
Revises: c5b19e07d3a2
Create Date: 2026-12-03
"""

import sqlalchemy as sa
from alembic import op

revision = "e8a4c2d61f07"
down_revision = "c5b19e07d3a2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "memory_facts",
        sa.Column("owner_principal", sa.String(length=255), nullable=False),
        sa.Column("subject", sa.String(length=255), nullable=False),
        sa.Column("predicate", sa.String(length=255), nullable=False),
        sa.Column("object", sa.Text(), nullable=False),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_to", sa.DateTime(timezone=True), nullable=True),
        sa.Column("superseded_by", sa.UUID(), nullable=True),
        sa.Column("source_message_id", sa.UUID(), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["superseded_by"],
            ["memory_facts.id"],
            name=op.f("fk_memory_facts_superseded_by_memory_facts"),
            deferrable=True,
            initially="DEFERRED",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_memory_facts")),
    )
    op.create_index(
        "ix_memory_facts_owner_claim",
        "memory_facts",
        ["owner_principal", "subject", "predicate"],
    )
    op.create_index(
        "uq_memory_facts_current_claim",
        "memory_facts",
        ["owner_principal", "subject", "predicate"],
        unique=True,
        postgresql_where=sa.text("valid_to IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_memory_facts_current_claim", table_name="memory_facts")
    op.drop_index("ix_memory_facts_owner_claim", table_name="memory_facts")
    op.drop_table("memory_facts")
