"""Workload credentials for the Discord principals of the memory suite, minted like the bot does."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from uuid import uuid4

import httpx
import jwt

from app.config.settings import settings

# Short on purpose: Core refuses workload tokens that live longer than five minutes (IAM-009).
TOKEN_LIFETIME_SECONDS = 120
WORKLOAD_SCOPES = ("chat:write", "chat:clear")
SECRET_VARIABLE = "DISCORD_WORKLOAD_JWT_SECRET"
LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


class SigningRefusedError(RuntimeError):
    """A bot credential may not be signed for this target or without its secret."""


def is_local_base_url(base_url: str) -> bool:
    """Parsed by the client's own URL parser, so the check and the request agree on the host."""
    try:
        url = httpx.URL(base_url)
    except httpx.InvalidURL:
        return False
    return url.scheme in {"http", "https"} and url.host in LOCAL_HOSTS


@dataclass(frozen=True)
class WorkloadSigner:
    # Kept out of repr so a logged or reported signer never shows it (STD-SEC-002).
    secret: str = field(repr=False)
    issuer: str
    audience: str
    algorithm: str
    target: str

    def __post_init__(self) -> None:
        if not is_local_base_url(self.target):
            raise SigningRefusedError(
                "bot credentials are only signed for localhost, 127.0.0.1 or [::1]"
            )

    @classmethod
    def from_environment(cls, target: str) -> WorkloadSigner:
        """The secret comes from the process environment alone, never from a settings file."""
        secret = os.environ.get(SECRET_VARIABLE, "")
        if not secret:
            raise SigningRefusedError(f"export {SECRET_VARIABLE} to sign bot credentials")
        return cls(
            secret=secret,
            issuer=settings.DISCORD_WORKLOAD_JWT_ISSUER,
            audience=settings.JWT_AUDIENCE,
            algorithm=settings.JWT_ALGORITHM,
            target=target,
        )

    def mint(
        self,
        *,
        user_id: str,
        guild_id: str | None,
        channel_id: str,
        memory_scope: str | None = None,
        now: float | None = None,
    ) -> str:
        issued = int(now if now is not None else time.time())
        claims = {
            "sub": user_id,
            "tenant_id": guild_id,
            "channel_id": channel_id,
            "scopes": list(WORKLOAD_SCOPES),
            "token_use": "workload",
            "source": "discord",
            "iss": self.issuer,
            "aud": self.audience,
            "iat": issued,
            "exp": issued + TOKEN_LIFETIME_SECONDS,
            "jti": str(uuid4()),
        }
        # The bot sends this claim only for a Private channel.
        if memory_scope:
            claims["memory_scope"] = memory_scope
        return jwt.encode(claims, self.secret, algorithm=self.algorithm)
