"""Cloudflare Turnstile adapter: server-side siteverify of a widget token.

The token and secret are never logged (MON-013); only the outcome is.
"""

from __future__ import annotations

import httpx

from app.domain.interfaces.human_check import IHumanCheck
from app.infrastructure.logging.logger import get_logger

TURNSTILE_VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
# Cloudflare documents 2048 characters as the token ceiling; longer values are never valid.
MAX_TOKEN_CHARS = 2048

log = get_logger(__name__)


class NoOpHumanCheck(IHumanCheck):
    """Used while Turnstile is disabled: every request passes."""

    @property
    def enforced(self) -> bool:
        return False

    async def verify(self, token: str | None, remote_ip: str | None) -> bool:
        return True


class TurnstileHumanCheck(IHumanCheck):
    def __init__(
        self, *, secret_key: str, http_client: httpx.AsyncClient, timeout_seconds: float = 5.0
    ) -> None:
        self._secret_key = secret_key
        self._http = http_client
        self._timeout = timeout_seconds

    @property
    def enforced(self) -> bool:
        return True

    async def verify(self, token: str | None, remote_ip: str | None) -> bool:
        if not token or len(token) > MAX_TOKEN_CHARS:
            log.info("Human check rejected", reason_code="missing_token")
            return False
        form = {"secret": self._secret_key, "response": token}
        if remote_ip:
            form["remoteip"] = remote_ip
        try:
            response = await self._http.post(
                TURNSTILE_VERIFY_URL, data=form, timeout=self._timeout
            )
            payload = response.json()
        except (httpx.HTTPError, ValueError):
            # Fail closed: the guarded endpoints send e-mail or spend LLM budget, so an
            # unreachable Cloudflare must not open them to bots.
            log.warning("Human check unavailable", reason_code="verify_unreachable")
            return False
        passed = response.status_code == 200 and payload.get("success") is True
        log.info("Human check completed", outcome="passed" if passed else "failed")
        return passed
