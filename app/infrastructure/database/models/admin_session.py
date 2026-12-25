"""Server-side Admin sessions, separate from chat refresh sessions (SEC-ADM-003)."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.database.models.base import Base

DIGEST_LENGTH = 64


class AdminSessionModel(Base):
    __tablename__ = "admin_sessions"
    __table_args__ = (
        Index(
            "ix_admin_sessions_active_account",
            "account_id",
            postgresql_where=text("revoked_at IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(
        String(DIGEST_LENGTH),
        nullable=False,
        unique=True,
        info={"pii": True, "export": False, "export_reason": "credential verifier"},
    )
    csrf_hash: Mapped[str] = mapped_column(
        String(DIGEST_LENGTH),
        nullable=False,
        info={"pii": True, "export": False, "export_reason": "credential verifier"},
    )
    authz_ver: Mapped[int] = mapped_column(Integer, nullable=False)
    enrollment_only: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
