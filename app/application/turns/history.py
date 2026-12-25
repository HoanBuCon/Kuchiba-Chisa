"""Stored exchanges as the chat messages a model reads."""

from __future__ import annotations

from collections.abc import Iterable


def chat_history(exchanges: Iterable[tuple[str, str]]) -> list[dict[str, str]]:
    """Each exchange is (question, answer), so stored rows and domain records both fit."""
    messages: list[dict[str, str]] = []
    for question, answer in exchanges:
        messages.append({"role": "user", "content": question})
        messages.append({"role": "assistant", "content": answer})
    return messages
