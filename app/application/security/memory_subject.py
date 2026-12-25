"""The storage key personal memory is filed under for a verified principal."""

from uuid import UUID

from app.domain.value_objects.principal import PrincipalContext
from app.shared.utils.user_identity import normalize_user_id, normalize_user_id_str


def guild_member_key(guild_id: str, discord_user_id: str) -> str:
    """One memory per (guild, user); the only place this key shape is spelled out."""
    return f"discord:{guild_id}:{discord_user_id}"


def _memory_key(principal: PrincipalContext, subject_id: str) -> str:
    # Guild bot tokens get one memory per (guild, user); DMs and web keep the plain id.
    if principal.authentication == "workload" and principal.tenant_id:
        return guild_member_key(principal.tenant_id, subject_id)
    return subject_id


def memory_subject(principal: PrincipalContext, subject_id: str | None = None) -> str:
    """Canonical memory owner string; `subject_id` names another member for elevated erasure."""
    return normalize_user_id_str(_memory_key(principal, subject_id or principal.subject_id))


def memory_subject_uuid(principal: PrincipalContext, subject_id: str | None = None) -> UUID:
    """UUID form of the memory owner, for consent and emotion records."""
    return normalize_user_id(_memory_key(principal, subject_id or principal.subject_id))
