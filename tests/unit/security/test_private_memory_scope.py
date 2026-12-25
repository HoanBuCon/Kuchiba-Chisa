"""R-001: a Discord Private channel keeps its own memory owner while the guild stays the tenant."""

from __future__ import annotations

import time
from dataclasses import replace

import jwt
import pytest

from app.application.security.chat_admission import ChatAdmissionControl, ChatQuotaLimits
from app.application.security.memory_subject import memory_subject, memory_subject_uuid
from app.config.settings import settings
from app.domain.models.thread import channel_thread_id
from app.domain.value_objects.principal import PrincipalContext
from app.infrastructure.security.jwt_authenticator import AuthenticationError, jwt_authenticator
from app.shared.utils.user_identity import normalize_user_id_str

GUILD = "1001"
CHANNEL = "2001"
USER = "3001"

SEMI = PrincipalContext(
    subject_id=USER,
    tenant_id=GUILD,
    channel_id="2002",
    source="discord",
    kind="workload",
    scopes=frozenset({"chat:write"}),
    authentication="workload",
)
PRIVATE = replace(SEMI, channel_id=CHANNEL, memory_scope=CHANNEL)


def _token(token_use: str = "workload", **extra) -> str:
    is_workload = token_use == "workload"
    now = int(time.time())
    claims = {
        "sub": USER,
        "scopes": ["chat:write"],
        "token_use": token_use,
        "source": "discord" if is_workload else "web",
        "iss": settings.DISCORD_WORKLOAD_JWT_ISSUER if is_workload else settings.JWT_ISSUER,
        "aud": settings.JWT_AUDIENCE,
        "iat": now,
        "exp": now + 120,
        **extra,
    }
    secret = settings.DISCORD_WORKLOAD_JWT_SECRET if is_workload else settings.JWT_SECRET
    return jwt.encode(claims, secret, algorithm=settings.JWT_ALGORITHM)


def test_a_private_channel_and_the_rest_of_the_guild_have_different_owners() -> None:
    assert memory_subject(PRIVATE) != memory_subject(SEMI)
    assert memory_subject_uuid(PRIVATE) != memory_subject_uuid(SEMI)
    assert memory_subject(PRIVATE) == normalize_user_id_str(f"discord:{GUILD}:ch:{CHANNEL}:{USER}")


def test_two_private_channels_do_not_share_an_owner() -> None:
    assert memory_subject(PRIVATE) != memory_subject(replace(PRIVATE, memory_scope="2003"))


def test_semi_private_and_community_channels_keep_the_guild_owner() -> None:
    guild_owner = normalize_user_id_str(f"discord:{GUILD}:{USER}")

    assert memory_subject(SEMI) == guild_owner
    assert memory_subject(replace(SEMI, channel_id="2004")) == guild_owner


def test_a_dm_owner_is_unchanged() -> None:
    dm = replace(SEMI, tenant_id=None)

    assert memory_subject(dm) == normalize_user_id_str(USER)


def test_a_private_channel_has_its_own_thread() -> None:
    assert channel_thread_id(memory_subject(PRIVATE), GUILD, CHANNEL) != channel_thread_id(
        memory_subject(replace(PRIVATE, memory_scope=None)), GUILD, CHANNEL
    )


def test_quota_stays_on_the_guild_and_the_user_in_a_private_channel() -> None:
    limits = ChatQuotaLimits(10, 10, 10, 10, 10, 10, 10, 10)
    control = ChatAdmissionControl(store=None, limits=limits, enabled=True, account_exists=None)

    assert control.counters(PRIVATE, None, 0) == control.counters(SEMI, None, 0)
    assert PRIVATE.tenant_id == GUILD


def test_a_workload_token_carries_the_scope_and_keeps_the_guild_as_tenant() -> None:
    principal = jwt_authenticator.authenticate_token(
        _token(tenant_id=GUILD, memory_scope=CHANNEL)
    )

    assert (principal.tenant_id, principal.memory_scope) == (GUILD, CHANNEL)


def test_a_workload_token_without_the_claim_has_no_scope() -> None:
    assert jwt_authenticator.authenticate_token(_token(tenant_id=GUILD)).memory_scope is None


@pytest.mark.parametrize("value", ["", "abc", "20 01", "2001:3002", "-2001", "1" * 21, 2001, []])
def test_a_malformed_scope_is_rejected(value) -> None:
    with pytest.raises(AuthenticationError):
        jwt_authenticator.authenticate_token(_token(tenant_id=GUILD, memory_scope=value))


def test_a_scope_without_a_guild_is_rejected() -> None:
    with pytest.raises(AuthenticationError):
        jwt_authenticator.authenticate_token(_token(memory_scope=CHANNEL))


def test_a_web_token_may_not_claim_a_scope() -> None:
    with pytest.raises(AuthenticationError):
        jwt_authenticator.authenticate_token(
            _token("web", tenant_id=GUILD, memory_scope=CHANNEL)
        )
