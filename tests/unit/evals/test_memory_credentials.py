"""Workload tokens of the memory suite verify like the bot's, and stay on localhost."""

import jwt
import pytest

from evals.memory.credentials import (
    TOKEN_LIFETIME_SECONDS,
    WorkloadSigner,
    is_local_base_url,
)

SIGNER = WorkloadSigner("s" * 40, "issuer", "audience", "HS256")


def test_token_carries_the_guild_user_and_channel_and_expires_soon() -> None:
    token = SIGNER.mint(user_id="u", guild_id="g", channel_id="c", now=1_000)

    claims = jwt.decode(
        token,
        SIGNER.secret,
        algorithms=["HS256"],
        audience="audience",
        issuer="issuer",
        options={"verify_exp": False, "verify_iat": False},
    )

    assert (claims["sub"], claims["tenant_id"], claims["channel_id"]) == ("u", "g", "c")
    assert claims["token_use"] == "workload" and claims["source"] == "discord"
    assert claims["exp"] - claims["iat"] == TOKEN_LIFETIME_SECONDS


@pytest.mark.parametrize(
    ("url", "local"),
    [
        ("http://localhost:8000", True),
        ("http://127.0.0.1:8000/api", True),
        ("http://[::1]:8000", True),
        ("http://api.chisa.test", True),
        ("https://chisa.example.com", False),
        ("http://localhost.evil.com", False),
    ],
)
def test_only_local_hosts_are_allowed(url: str, local: bool) -> None:
    assert is_local_base_url(url) is local
