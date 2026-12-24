"""Escaping for untrusted text placed between prompt tags (STD-AI-009)."""

from __future__ import annotations


def escape_fence(text: str) -> str:
    """Untrusted text must not be able to open or close a tag."""
    return text.replace("<", "&lt;").replace(">", "&gt;")
