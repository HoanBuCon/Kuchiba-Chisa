from dataclasses import dataclass
from uuid import UUID

EMOTION_DIMENSIONS = (
    "joy",
    "sadness",
    "trust",
    "attachment",
    "irritation",
    "shyness",
    "curiosity",
    "comfort",
)


@dataclass
class EmotionState:
    user_id: UUID
    joy: float = 0.15
    sadness: float = 0.00
    trust: float = 0.50
    attachment: float = 0.00
    irritation: float = 0.00
    shyness: float = 0.00
    curiosity: float = 0.10
    comfort: float = 0.50
    updated_at: int = 0
    trust_peak: float = 0.50
    attachment_peak: float = 0.00
    bond_bucket_trust: float = 0.00
    bond_bucket_attachment: float = 0.00
    negative_ratio: float = 0.00
    mood_valence: float = 0.00
    last_directive: str | None = None
    # Reunion sitting (B4): the gap that opened it and the user messages sent since.
    reunion_absence_hours: float = 0.00
    reunion_messages: int = 0
    # Read view only, never stored: the RESONA v3 mood flag turns the cause-first posture rules on.
    posture_rules: bool = False
    # Read view only: the speaker's own state when `self` blends in a room's mood (guild turns).
    speaker: "EmotionState | None" = None

    def values(self) -> dict[str, float]:
        """The eight RESONA dimensions by name."""
        return {name: getattr(self, name) for name in EMOTION_DIMENSIONS}


@dataclass(frozen=True)
class EmotionMutation:
    """One turn's additive emotion mutation, applied atomically to canonical state."""

    joy: float = 0.0
    sadness: float = 0.0
    trust: float = 0.0
    irritation: float = 0.0
    attachment: float = 0.0
    shyness: float = 0.0
    curiosity: float = 0.0
    comfort: float = 0.0
    # Peaks are candidates kept only when higher than the stored peak (EMO-008).
    trust_peak: float | None = None
    attachment_peak: float | None = None
    # Bucket, ratio and mood are additive deltas, clamped to their ranges when stored.
    bond_bucket_trust: float = 0.0
    bond_bucket_attachment: float = 0.0
    negative_ratio: float = 0.0
    mood_valence: float = 0.0
    last_directive: str | None = None
    # Reunion sitting values are absolute; None leaves the stored value alone.
    reunion_absence_hours: float | None = None
    reunion_messages: int | None = None
