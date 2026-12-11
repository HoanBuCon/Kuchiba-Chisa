"""Workload credentials for the Discord principals of the memory suite, minted like the bot does."""

from __future__ import annotations

import time
from dataclasses import dataclass
from urllib.parse import urlparse
from uuid import uuid4

import jwt

from app.config.settings import settings

# Short on purpose: Core refuses workload tokens that live longer than five minutes (IAM-009).
TOKEN_LIFETIME_SECONDS = 120
WORKLOAD_SCOPES = ("chat:write", "chat:clear")
LOCAL_HOST_SUFFIXES = (".localhost", ".test")
LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


@dataclass(frozen=True)
class WorkloadSigner:
    secret: str
    issuer: str
    audience: str
    algorithm: str

    @classmethod
    def from_settings(cls) -> WorkloadSigner:
        return cls(
            secret=settings.DISCORD_WORKLOAD_JWT_SECRET,
            issuer=settings.DISCORD_WORKLOAD_JWT_ISSUER,
            audience=settings.JWT_AUDIENCE,
            algorithm=settings.JWT_ALGORITHM,
        )

    def mint(
        self, *, user_id: str, guild_id: str, channel_id: str, now: float | None = None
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
        return jwt.encode(claims, self.secret, algorithm=self.algorithm)


def is_local_base_url(base_url: str) -> bool:
    """The suite signs bot credentials, so it only talks to a development server."""
    host = urlparse(base_url).hostname or ""
    return host in LOCAL_HOSTS or host.endswith(LOCAL_HOST_SUFFIXES)
