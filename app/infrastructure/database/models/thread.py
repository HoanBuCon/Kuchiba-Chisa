"""v2 threads and turns; separate from legacy messages, which need a users row guests lack."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    false,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.database.models.base import Base, UUIDMixin

OWNER_LENGTH = 255
LABEL_LENGTH = 32


class ThreadModel(Base, UUIDMixin):
    __tablename__ = "threads"

    owner_principal: Mapped[str] = mapped_column(String(OWNER_LENGTH), nullable=False)
    channel: Mapped[str] = mapped_column(String(LABEL_LENGTH), nullable=False)
    mode: Mapped[str] = mapped_column(String(LABEL_LENGTH), nullable=False)
    title: Mapped[str | None] = mapped_column(
        String(OWNER_LENGTH), nullable=True, info={"pii": True}
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # A guest's owner key is a hash of its session id, so only this marker finds its threads.
    is_guest: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )

    __table_args__ = (
        Index("ix_threads_owner_created", "owner_principal", "created_at"),
        Index("ix_threads_guest_created", "created_at", postgresql_where=text("is_guest")),
    )


class ThreadTurnModel(Base, UUIDMixin):
    __tablename__ = "thread_turns"

    thread_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("threads.id", ondelete="CASCADE"), nullable=False
    )
    turn_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False, info={"pii": True})
    answer: Mapped[str] = mapped_column(Text, nullable=False, info={"pii": True})
    mode_requested: Mapped[str] = mapped_column(String(LABEL_LENGTH), nullable=False)
    mode_effective: Mapped[str] = mapped_column(String(LABEL_LENGTH), nullable=False)
    lane: Mapped[str] = mapped_column(String(LABEL_LENGTH), nullable=False)
    status: Mapped[str] = mapped_column(String(LABEL_LENGTH), nullable=False)
    downgrade_reason: Mapped[str | None] = mapped_column(String(LABEL_LENGTH), nullable=True)
    llm_calls: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tool_calls: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    # Null on turns stored before usage was recorded (COST-001).
    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cached_input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    citations: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    degraded: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        UniqueConstraint("thread_id", "turn_id", name="uq_thread_turns_turn"),
        Index("ix_thread_turns_thread_created", "thread_id", "created_at"),
    )


class CoreMemoryConsolidationModel(Base):
    """What the consolidation job has folded in, and which core entries it wrote itself."""

    __tablename__ = "core_memory_consolidation"

    owner_principal: Mapped[str] = mapped_column(String(OWNER_LENGTH), primary_key=True)
    consolidated_through: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    job_owned: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, info={"pii": True})
    boundary_ids: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class ThreadSummaryModel(Base):
    """One rolling summary per thread; the cascade removes it with the thread (CONV-004)."""

    __tablename__ = "thread_summaries"

    thread_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("threads.id", ondelete="CASCADE"), primary_key=True
    )
    summary: Mapped[str] = mapped_column(Text, nullable=False, info={"pii": True})
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    covered_turn_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class CoreMemoryModel(Base):
    __tablename__ = "core_memory"

    owner_principal: Mapped[str] = mapped_column(String(OWNER_LENGTH), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    content: Mapped[dict] = mapped_column(JSONB, nullable=False, info={"pii": True})
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class ChannelModeCeilingModel(Base):
    """Not personal data: it describes a channel, so member erasure leaves it alone."""

    __tablename__ = "channel_mode_ceilings"

    guild_id: Mapped[str] = mapped_column(String(OWNER_LENGTH), primary_key=True)
    channel_id: Mapped[str] = mapped_column(String(OWNER_LENGTH), primary_key=True)
    ceiling: Mapped[str] = mapped_column(String(LABEL_LENGTH), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
