"""Redis counters that ration paid web searches (ADV-013); reuses the chat quota's atomic script."""

from __future__ import annotations

import hashlib
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from app.domain.interfaces.web_budget import IWebBudget, WebBudgetVerdict
from app.infrastructure.logging.logger import get_logger

log = get_logger(__name__)

KEY_PREFIX = "chisa:webbudget:v1"
MINUTE_SECONDS = 60
DIGEST_CHARS = 32
# Counter keys carry their own window id, so a lingering key is never read again.
KEY_TTL_FACTOR = 2


class QuotaStore(Protocol):
    async def consume_daily_quota(self, keys: list[str], limits: list[int], ttl: int) -> int: ...


@dataclass(frozen=True)
class WebBudgetLimits:
    window_seconds: int
    per_subject: int
    per_guild: int
    global_per_minute: int


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:DIGEST_CHARS]


class RedisWebBudget(IWebBudget):
    """Fixed windows: cheap and atomic, at the price of a burst across a window edge."""

    def __init__(
        self,
        store: QuotaStore,
        limits: WebBudgetLimits,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._store = store
        self._limits = limits
        self._clock = clock

    async def reserve(self, owner: str, guild: str | None) -> WebBudgetVerdict:
        scopes = self._scopes(owner, guild)
        keys = [key for _, key, _ in scopes]
        limits = [limit for _, _, limit in scopes]
        ttl = self._limits.window_seconds * KEY_TTL_FACTOR
        try:
            exceeded = await self._store.consume_daily_quota(keys, limits, ttl)
        except Exception as error:  # noqa: BLE001 - an unreadable counter must not spend credits
            log.warning("Web budget store unavailable", error_type=type(error).__name__)
            return WebBudgetVerdict.UNAVAILABLE
        return WebBudgetVerdict.ALLOWED if not exceeded else scopes[exceeded - 1][0]

    def _scopes(self, owner: str, guild: str | None) -> list[tuple[WebBudgetVerdict, str, int]]:
        now = self._clock()
        window = int(now // self._limits.window_seconds)
        minute = int(now // MINUTE_SECONDS)
        scopes = [
            (
                WebBudgetVerdict.GLOBAL,
                f"{KEY_PREFIX}:global:{minute}",
                self._limits.global_per_minute,
            ),
            (
                WebBudgetVerdict.SUBJECT,
                f"{KEY_PREFIX}:subject:{window}:{_digest(owner)}",
                self._limits.per_subject,
            ),
        ]
        if guild:
            scopes.append(
                (
                    WebBudgetVerdict.GUILD,
                    f"{KEY_PREFIX}:guild:{window}:{_digest(guild)}",
                    self._limits.per_guild,
                )
            )
        return scopes
