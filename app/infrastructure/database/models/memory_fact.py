"""Facts with a time of validity (MEM-004); keyed like core memory, by the memory subject."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Index, String, Text, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.database.models.base import Base, UUIDMixin

OWNER_LENGTH = 255
CLAIM_LENGTH = 255


class MemoryFactModel(Base, UUIDMixin):
    __tablename__ = "memory_facts"

    owner_principal: Mapped[str] = mapped_column(String(OWNER_LENGTH), nullable=False)
    subject: Mapped[str] = mapped_column(String(CLAIM_LENGTH), nullable=False, info={"pii": True})
    predicate: Mapped[str] = mapped_column(String(CLAIM_LENGTH), nullable=False, info={"pii": True})
    object: Mapped[str] = mapped_column(Text, nullable=False, info={"pii": True})
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    valid_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Deferred so the old fact can be closed pointing at a row inserted right after it.
    superseded_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("memory_facts.id", deferrable=True, initially="DEFERRED"), nullable=True
    )
    # No foreign key: v2 turns are not rows of `messages`, and erasure removes facts by owner.
    source_message_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("ix_memory_facts_owner_claim", "owner_principal", "subject", "predicate"),
        Index(
            "uq_memory_facts_current_claim",
            "owner_principal",
            "subject",
            "predicate",
            unique=True,
            postgresql_where=text("valid_to IS NULL"),
        ),
    )
