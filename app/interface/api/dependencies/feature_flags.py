"""Route dependencies that hide an API surface while its flag is off."""

from __future__ import annotations

from app.config.settings import settings
from app.interface.api.dependencies.errors import not_found


def require_chat_v2() -> None:
    if not settings.CHAT_V2_ENABLED:
        raise not_found()
