import uuid

from sqlalchemy import BigInteger, Float, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.database.models.base import Base


class EmotionState(Base):
    """
    Multi-User Safe Emotional State.
    Each user has exactly one isolated emotional state profile mapping.
    """
    __tablename__ = "emotion_state"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
        doc="The unique ID of the user",
    )
    
    # Core Emotion Spectrum
    joy: Mapped[float] = mapped_column(Float, default=0.15, nullable=False, info={"pii": True})
    sadness: Mapped[float] = mapped_column(Float, default=0.00, nullable=False, info={"pii": True})
    trust: Mapped[float] = mapped_column(Float, default=0.50, nullable=False, info={"pii": True})
    attachment: Mapped[float] = mapped_column(
        Float, default=0.00, nullable=False, info={"pii": True}
    )
    irritation: Mapped[float] = mapped_column(
        Float, default=0.00, nullable=False, info={"pii": True}
    )
    shyness: Mapped[float] = mapped_column(Float, default=0.00, nullable=False, info={"pii": True})
    curiosity: Mapped[float] = mapped_column(
        Float, default=0.10, nullable=False, info={"pii": True}
    )
    comfort: Mapped[float] = mapped_column(Float, default=0.50, nullable=False, info={"pii": True})
    
    # Unix timestamp for decay calculation
    updated_at: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
        doc="Unix timestamp in milliseconds",
    )

    # RESONA v2 relationship pace and mood (EMO-008)
    trust_peak: Mapped[float] = mapped_column(
        Float, default=0.50, nullable=False, info={"pii": True}
    )
    attachment_peak: Mapped[float] = mapped_column(
        Float, default=0.00, nullable=False, info={"pii": True}
    )
    bond_bucket_trust: Mapped[float] = mapped_column(Float, default=0.00, nullable=False)
    bond_bucket_attachment: Mapped[float] = mapped_column(Float, default=0.00, nullable=False)
    negative_ratio: Mapped[float] = mapped_column(
        Float, default=0.00, nullable=False, info={"pii": True}
    )
    mood_valence: Mapped[float] = mapped_column(
        Float, default=0.00, nullable=False, info={"pii": True}
    )
    last_directive: Mapped[str | None] = mapped_column(String(32), nullable=True)

    # Reunion sitting (B4): the absence that opened it and the user messages sent since.
    reunion_absence_hours: Mapped[float] = mapped_column(Float, default=0.00, nullable=False)
    reunion_messages: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
