"""IAM-009: workload `sub` and `tenant_id` become storage keys, so only Discord ids are accepted."""

from __future__ import annotations

import time

import jwt
import pytest

from app.config.settings import settings
from app.infrastructure.security.jwt_authenticator import AuthenticationError, jwt_authenticator

MALFORMED = (
    "1:ch:2",
    "guild-1",
    "DM",
    "11111111-2222-4333-8444-555555555555",
    "1" * 21,
    " 1",
    "1\n",
    "\u0661\u0662",
)


def _token(**claims) -> str:
    now = int(time.time())
    base = {
        "sub": "3001",
        "scopes": ["chat:write"],
        "token_use": "workload",
        "source": "discord",
        "iss": settings.DISCORD_WORKLOAD_JWT_ISSUER,
        "aud": settings.JWT_AUDIENCE,
        "iat": now,
        "exp": now + 120,
    }
    return jwt.encode(
        {**base, **claims}, settings.DISCORD_WORKLOAD_JWT_SECRET, settings.JWT_ALGORITHM
    )


@pytest.mark.parametrize("value", MALFORMED)
@pytest.mark.parametrize("claim", ["sub", "tenant_id"])
def test_a_malformed_id_claim_is_rejected(claim: str, value: str) -> None:
    with pytest.raises(AuthenticationError):
        jwt_authenticator.authenticate_token(_token(**{"tenant_id": "1001", claim: value}))


@pytest.mark.parametrize("tenant", [{}, {"tenant_id": None}])
def test_a_direct_message_token_needs_no_tenant(tenant: dict) -> None:
    principal = jwt_authenticator.authenticate_token(_token(**tenant))

    assert (principal.subject_id, principal.tenant_id) == ("3001", None)


def test_the_bots_guild_admin_subject_is_accepted() -> None:
    principal = jwt_authenticator.authenticate_token(_token(sub="0", tenant_id="1001"))

    assert principal.subject_id == "0"
