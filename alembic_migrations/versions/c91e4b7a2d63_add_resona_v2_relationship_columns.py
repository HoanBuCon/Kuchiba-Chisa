"""Add the RESONA v2 relationship pace and mood columns (EMO-001, EMO-008).

Existing rows start with their current trust and attachment as the peak, so the
absence floor never sits above what the user has actually reached.

Reversibility: conditional - discards relationship peaks, buckets and mood.
Revision ID: c91e4b7a2d63
Revises: a7d3f1c58e29
Create Date: 2026-12-09
"""

import sqlalchemy as sa
from alembic import op

revision = "c91e4b7a2d63"
down_revision = "a7d3f1c58e29"
branch_labels = None
depends_on = None

_ZERO_FLOAT_COLUMNS = (
    "bond_bucket_trust",
    "bond_bucket_attachment",
    "negative_ratio",
    "mood_valence",
)


def upgrade() -> None:
    for peak in ("trust_peak", "attachment_peak"):
        op.add_column(
            "emotion_state",
            sa.Column(peak, sa.Float(), nullable=False, server_default=sa.text("0.0")),
        )
    op.execute("UPDATE emotion_state SET trust_peak = trust, attachment_peak = attachment")
    for name in _ZERO_FLOAT_COLUMNS:
        op.add_column(
            "emotion_state",
            sa.Column(name, sa.Float(), nullable=False, server_default=sa.text("0.0")),
        )
    op.add_column("emotion_state", sa.Column("last_directive", sa.String(length=32), nullable=True))
    for name in ("trust_peak", "attachment_peak", *_ZERO_FLOAT_COLUMNS):
        op.alter_column("emotion_state", name, server_default=None)


def downgrade() -> None:
    op.drop_column("emotion_state", "last_directive")
    for name in (*reversed(_ZERO_FLOAT_COLUMNS), "attachment_peak", "trust_peak"):
        op.drop_column("emotion_state", name)
