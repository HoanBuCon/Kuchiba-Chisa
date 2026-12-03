"""Spots an explicit "remember this" request by fixed patterns, never by a model (MEM-006)."""

from __future__ import annotations

import re

MAX_REMEMBER_CHARS = 300
_ADDRESS_ONLY = frozenset({"anh", "chị", "mình", "tôi", "em"})

_ADDRESS = r"(?:(?:em|chisa)(?:\s+ơi)?\s*,?\s+)?(?:(?:hãy|xin|làm ơn)\s+)?"
# "nhớ em quá" is longing, not a command, so Vietnamese needs a helper word or "là/rằng" after it.
_VIETNAMESE = (
    r"(?:nhớ|ghi nhớ)\s+(?:(?:giúp|giùm|hộ)(?:\s+(?:anh|chị|mình|tôi))?(?:\s+(?:là|rằng))?"
    r"|(?:là|rằng))"
)
_ENGLISH = (
    r"(?:(?:please\s+)?remember(?:\s+that\b|\s*:)|please\s+remember\b"
    r"|don'?t\s+forget\s+that\b)"
)
_REQUEST = re.compile(
    rf"^\s*{_ADDRESS}(?:{_VIETNAMESE}|{_ENGLISH})[\s:,]*(?P<content>\S.*)$",
    re.IGNORECASE | re.DOTALL,
)


def remember_request(message: str) -> str | None:
    """The thing to remember, or None when the message is not a plain request to remember."""
    matched = _REQUEST.match(message)
    if matched is None:
        return None
    content = matched.group("content").strip()
    # A question ("em nhớ là gì không?") asks what Chisa recalls; it gives nothing to store.
    if not content or content.endswith("?") or content.casefold() in _ADDRESS_ONLY:
        return None
    return content[:MAX_REMEMBER_CHARS]
