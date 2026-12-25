"""The reunion sitting: how long "Senpai just came back" stays true after a long absence (B4)."""

from __future__ import annotations

from typing import Any

from app.domain.entities.emotion import EmotionState
from app.domain.services.resona import relationship

SECONDS_PER_HOUR = 3600.0
# A gap this long makes the next message a reunion.
REUNION_ABSENCE_HOURS = 24.0
# The sitting ends after this much silence, or after this many messages with the reunion as #1.
SITTING_SILENCE_SEC = 30 * 60.0
SITTING_MESSAGES = 5


def is_open(reunion_messages: int, silence_sec: float) -> bool:
    """True while the messages after a reunion are still part of the same sitting."""
    return 1 <= reunion_messages < SITTING_MESSAGES and silence_sec < SITTING_SILENCE_SEC


def reunion_fields(stored: EmotionState, now_ms: int) -> dict[str, Any]:
    """The sitting columns after the message that arrives at now_ms (absolute values)."""
    silence_sec = relationship.elapsed_seconds(stored.updated_at, now_ms)
    if silence_sec / SECONDS_PER_HOUR >= REUNION_ABSENCE_HOURS:
        return {"reunion_absence_hours": silence_sec / SECONDS_PER_HOUR, "reunion_messages": 1}
    if is_open(stored.reunion_messages, silence_sec):
        return {
            "reunion_absence_hours": stored.reunion_absence_hours,
            "reunion_messages": stored.reunion_messages + 1,
        }
    return {"reunion_absence_hours": 0.0, "reunion_messages": 0}
