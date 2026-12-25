"""Workload tokens of the memory suite verify like the bot's, and are only signed for localhost."""

import argparse

import httpx
import jwt
import pytest

from app.application.security.memory_subject import memory_subject_uuid
from app.infrastructure.security.jwt_authenticator import JwtAuthenticator
from app.shared.utils.user_identity import normalize_user_id
from evals.memory import cli, execute
from evals.memory.backend import HttpMemoryBackend, memory_key
from evals.memory.credentials import (
    SECRET_VARIABLE,
    TOKEN_LIFETIME_SECONDS,
    SigningRefusedError,
    WorkloadSigner,
    is_local_base_url,
)

LOCAL = "http://localhost:8000"
SIGNER = WorkloadSigner("s" * 40, "issuer", "audience", "HS256", LOCAL)
REMOTE_URLS = (
    "https://chisa.example.com",
    "http://localhost.evil.com",
    "http://localhost@evil.com",
    "http://api.chisa.test",
    "http://app.localhost",
    "http://0.0.0.0:8000",
    "http://10.0.0.5:8000",
    "ftp://localhost",
    "localhost:8000",
    "",
)


def test_token_carries_the_guild_user_and_channel_and_expires_soon() -> None:
    token = SIGNER.mint(user_id="3001", guild_id="1001", channel_id="c", now=1_000)

    claims = jwt.decode(
        token,
        SIGNER.secret,
        algorithms=["HS256"],
        audience="audience",
        issuer="issuer",
        options={"verify_exp": False, "verify_iat": False},
    )

    assert (claims["sub"], claims["tenant_id"], claims["channel_id"]) == ("3001", "1001", "c")
    assert claims["token_use"] == "workload" and claims["source"] == "discord"
    assert claims["exp"] - claims["iat"] == TOKEN_LIFETIME_SECONDS
    assert "memory_scope" not in claims


@pytest.mark.parametrize(
    ("guild", "channel_scope"), [("1001", None), ("1001", "123456789"), (None, None)]
)
def test_core_files_a_signed_token_under_the_owner_the_suite_polls(
    guild: str | None, channel_scope: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A guild member, a Private channel and a direct message, verified by Core's authenticator."""
    monkeypatch.setenv(SECRET_VARIABLE, "w" * 40)
    monkeypatch.setattr("app.config.settings.settings.DISCORD_WORKLOAD_JWT_SECRET", "w" * 40)
    token = WorkloadSigner.from_environment(LOCAL).mint(
        user_id="3001", guild_id=guild, channel_id="55", memory_scope=channel_scope
    )

    principal = JwtAuthenticator().authenticate_token(token)

    assert memory_subject_uuid(principal) == normalize_user_id(
        memory_key(guild, "3001", channel_scope)
    )


@pytest.mark.parametrize(
    "url", ["http://localhost:8000", "http://127.0.0.1/api", "http://[::1]:80"]
)
def test_local_hosts_are_allowed(url: str) -> None:
    assert is_local_base_url(url)


@pytest.mark.parametrize("url", REMOTE_URLS)
def test_nothing_is_signed_for_any_other_target(url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(SECRET_VARIABLE, "w" * 40)

    with pytest.raises(SigningRefusedError):
        WorkloadSigner.from_environment(url)


async def test_a_client_that_targets_a_remote_host_is_refused() -> None:
    async with httpx.AsyncClient(base_url="https://chisa.example.com") as client:
        with pytest.raises(SigningRefusedError):
            HttpMemoryBackend.over(client, SIGNER, jobs=None)  # type: ignore[arg-type]


def test_the_secret_comes_from_the_environment_only(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(SECRET_VARIABLE, raising=False)
    monkeypatch.setattr("app.config.settings.settings.DISCORD_WORKLOAD_JWT_SECRET", "f" * 40)

    with pytest.raises(SigningRefusedError, match=SECRET_VARIABLE):
        WorkloadSigner.from_environment(LOCAL)


def test_the_secret_never_shows_in_the_signer_repr() -> None:
    assert SIGNER.secret not in repr(SIGNER)


@pytest.mark.parametrize("base_url", [None, "https://chisa.example.com"])
def test_the_cli_refuses_to_sign_and_never_prints_the_secret(
    base_url: str | None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    monkeypatch.setenv(SECRET_VARIABLE, "w" * 40)
    args = argparse.Namespace(
        scenarios=cli.DEFAULT_PATH, base_url=base_url, category=None, split=None, limit=None,
        verified_only=False, no_judge=False, max_usd=2.0, estimate_only=False, dry_run=False,
        output=None,
    )  # fmt: skip

    assert execute.execute(args) == execute.EXIT_SIGNING_REFUSED

    out = capsys.readouterr().out
    assert "localhost" in out and "w" * 40 not in out
