"""Range limits shared by the emotion rules."""

from __future__ import annotations


def clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    """`value` held inside [low, high], the unit range unless told otherwise."""
    return max(low, min(high, value))


def clamp_magnitude(value: float, limit: float) -> float:
    """A signed change held inside [-limit, limit]."""
    return clamp(value, -limit, limit)
