"""How close Chisa lets Senpai get, decided by code from the RESONA state (ADR-0010)."""

from __future__ import annotations

from enum import IntEnum

from app.domain.entities.emotion import EmotionState

# Floors of the tiers named in the design: T2/T4/T5 for trust, A4/A5 for attachment.
ACQUAINTANCE_TRUST = 0.35
CONFIDANT_TRUST = 0.75
DEVOTED_TRUST = 0.90
DEEP_ATTACHMENT = 0.70
BONDED_ATTACHMENT = 0.88
# Provisional bar for "angry" until the multi-turn eval tunes it (design 4.8).
ANGRY_IRRITATION = 0.30


class IntimacyTier(IntEnum):
    K0 = 0
    K1 = 1
    K2 = 2
    K3 = 3


def _relationship_tier(trust: float, attachment: float) -> IntimacyTier:
    if trust < ACQUAINTANCE_TRUST:
        return IntimacyTier.K0
    if trust >= DEVOTED_TRUST and attachment >= BONDED_ATTACHMENT:
        return IntimacyTier.K3
    if trust >= CONFIDANT_TRUST or attachment >= DEEP_ATTACHMENT:
        return IntimacyTier.K2
    return IntimacyTier.K1


def intimacy_tier(state: EmotionState) -> IntimacyTier:
    """Anger or a low mood pulls the relationship tier down one step, never below K0."""
    tier = _relationship_tier(state.trust, state.attachment)
    if state.irritation >= ANGRY_IRRITATION or state.mood_valence < 0.0:
        return IntimacyTier(max(IntimacyTier.K0, tier - 1))
    return tier
