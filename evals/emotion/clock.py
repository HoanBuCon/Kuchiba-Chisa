"""A fake clock for the real engine: scenarios skip days without waiting (RESONA v2 §5.2).

The engine and the prompt builder read `time.time()`. Until the engine takes the time as a
parameter (P0.1), the suite swaps the `time` name inside those two modules for a proxy that
answers from a per-task clock, so scenarios running side by side each keep their own time.
"""

from __future__ import annotations

import re
import time as real_time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from unittest import mock

from app.domain.services import context_builder, emotion_engine

SECONDS = {"s": 1, "m": 60, "h": 3600, "d": 86_400}
DEFAULT_GAP_SECONDS = 75
_DURATION = re.compile(r"^(\d+(?:\.\d+)?)([smhd])$")
START_EPOCH_SECONDS = 1_800_000_000.0

_current: ContextVar[FakeClock | None] = ContextVar("emotion_eval_clock", default=None)


def parse_duration(text: str | int | float | None) -> float:
    """`75s`, `3h`, `30d` or a bare number of seconds; None means the default gap."""
    if text is None:
        return float(DEFAULT_GAP_SECONDS)
    if isinstance(text, int | float):
        return float(text)
    match = _DURATION.match(text.strip())
    if match is None:
        raise ValueError(f"bad duration: {text!r}")
    return float(match.group(1)) * SECONDS[match.group(2)]


class FakeClock:
    def __init__(self, start: float = START_EPOCH_SECONDS) -> None:
        self.now = start

    def advance(self, seconds: float) -> None:
        self.now += seconds


class _ClockedTime:
    """Stands in for the `time` module: `time()` follows the task's clock, the rest is real."""

    @staticmethod
    def time() -> float:
        clock = _current.get()
        return real_time.time() if clock is None else clock.now

    def __getattr__(self, name: str) -> object:
        return getattr(real_time, name)


@contextmanager
def use_clock(clock: FakeClock) -> Iterator[FakeClock]:
    """Make `clock` the time of the current task; other tasks are not affected."""
    token = _current.set(clock)
    try:
        yield clock
    finally:
        _current.reset(token)


@contextmanager
def install() -> Iterator[None]:
    """Route the engine's and the prompt builder's time reads through the per-task clocks."""
    proxy = _ClockedTime()
    with (
        mock.patch.object(emotion_engine, "time", proxy),
        mock.patch.object(context_builder, "time", proxy),
    ):
        yield
