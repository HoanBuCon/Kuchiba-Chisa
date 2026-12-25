"""Drop the corpus release tables, whose lifecycle was never wired to v2 (ADR-0002).

No production code created a release, and corpus_releases.job_id kept the v1 pipeline_jobs table
from being dropped. The runtime selects the corpus by KNOWLEDGE_CORPUS_VERSION.

Reversibility: conditional - downgrade recreates the tables empty, rows are not restored.
Revision ID: 5ae9214cd240
Revises: 2034836386be
Create Date: 2026-12-25 13:50:56.866517
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "5ae9214cd240"
down_revision: str | None = "2034836386be"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RELEASES = "corpus_releases"
AUDIT_EVENTS = "corpus_release_audit_events"
QUALITY_REPORTS = "corpus_release_quality_reports"
INDEXED_COLUMNS = {
    RELEASES: ("job_id", "source_id", "logical_collection", "corpus_version", "status"),
    AUDIT_EVENTS: ("release_id", "actor_id"),
    QUALITY_REPORTS: ("release_id",),
}
SCORE_COLUMNS = (
    "confidence_interval",
    "faithfulness",
    "answer_relevance",
    "context_recall",
    "context_precision",
    "citation_correctness",
    "retrieval_hit_at_5",
    "retrieval_mrr_at_10",
)
LEAK_COUNT_COLUMNS = (
    "critical_unsupported_claims",
    "cross_tenant_leakage_count",
    "prompt_leakage_count",
)


def upgrade() -> None:
    for table in (QUALITY_REPORTS, AUDIT_EVENTS, RELEASES):
        op.drop_table(table)


def downgrade() -> None:
    _create_releases()
    _create_audit_events()
    _create_quality_reports()
    for table, columns in INDEXED_COLUMNS.items():
        for column in columns:
            op.create_index(op.f(f"ix_{table}_{column}"), table, [column])


def _uuid(name: str) -> sa.Column:
    return sa.Column(name, postgresql.UUID(as_uuid=True), nullable=False)


def _text(name: str, length: int, *, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.String(length=length), nullable=nullable)


def _moment(name: str, *, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def _create_releases() -> None:
    op.create_table(
        RELEASES,
        _uuid("id"),
        _uuid("job_id"),
        _uuid("source_id"),
        _text("logical_collection", 32),
        _text("staging_collection", 192),
        _text("corpus_version", 64),
        sa.Column("parent_count", sa.Integer(), nullable=False),
        sa.Column("vector_count", sa.Integer(), nullable=False),
        _text("parent_manifest_checksum", 64),
        _text("vector_manifest_checksum", 64),
        _text("status", 24),
        _moment("created_at"),
        _moment("published_at", nullable=True),
        _text("previous_active_collection", 192, nullable=True),
        sa.ForeignKeyConstraint(["job_id"], ["pipeline_jobs.id"]),
        sa.ForeignKeyConstraint(["source_id"], ["ingestion_sources.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("job_id"),
        sa.UniqueConstraint("staging_collection"),
    )


def _create_audit_events() -> None:
    op.create_table(
        AUDIT_EVENTS,
        _uuid("id"),
        _uuid("release_id"),
        _text("actor_id", 128),
        _text("action", 24),
        _text("old_status", 24, nullable=True),
        _text("new_status", 24),
        _text("old_corpus_version", 64, nullable=True),
        _text("new_corpus_version", 64),
        _moment("occurred_at"),
        sa.ForeignKeyConstraint(["release_id"], [f"{RELEASES}.id"]),
        sa.PrimaryKeyConstraint("id"),
    )


def _create_quality_reports() -> None:
    op.create_table(
        QUALITY_REPORTS,
        _uuid("id"),
        _uuid("release_id"),
        _text("evaluator_version", 128),
        _text("dataset_version", 128),
        sa.Column("sample_size", sa.Integer(), nullable=False),
        *(sa.Column(name, sa.Float(), nullable=False) for name in SCORE_COLUMNS),
        *(sa.Column(name, sa.Integer(), nullable=False) for name in LEAK_COUNT_COLUMNS),
        sa.Column("human_audit_completed", sa.Boolean(), nullable=False),
        sa.Column("security_slice_passed", sa.Boolean(), nullable=False),
        _moment("evaluated_at"),
        sa.ForeignKeyConstraint(["release_id"], [f"{RELEASES}.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("release_id"),
    )
