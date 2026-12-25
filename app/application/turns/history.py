"""Stored exchanges as the chat messages a model reads."""

from __future__ import annotations

from collections.abc import Iterable, Iterator

from app.domain.models.thread import TurnRecord


def exchanges(turns: Iterable[TurnRecord]) -> Iterator[tuple[str, str]]:
    return ((turn.question, turn.answer) for turn in turns)


def chat_history(exchanges: Iterable[tuple[str, str]]) -> list[dict[str, str]]:
    """Each exchange is (question, answer), so stored rows and domain records both fit."""
    messages: list[dict[str, str]] = []
    for question, answer in exchanges:
        messages.append({"role": "user", "content": question})
        messages.append({"role": "assistant", "content": answer})
    return messages
