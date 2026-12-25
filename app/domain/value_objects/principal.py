"""Authenticated caller identity used at all application boundaries."""

from dataclasses import dataclass
from typing import Literal

PrincipalKind = Literal["user", "workload"]
PrincipalSource = Literal["web", "discord"]
# How a web principal authenticated. Accounts are server-verified identities;
# anonymous principals are server-minted, device-scoped sessions; "admin" is a separate Admin
# session (SEC-ADM-003) and never comes from a bearer token.
PrincipalAuthentication = Literal["anonymous", "account", "admin", "workload"]


@dataclass(frozen=True, slots=True)
class PrincipalContext:
    """Identity and authority extracted from a verified credential only.

    Request bodies, headers, paths, and external channel payloads must never
    construct this value.  They are untrusted input and may only be checked
    against this context by the authorization policy.
    """

    subject_id: str
    tenant_id: str | None
    channel_id: str | None
    source: PrincipalSource
    kind: PrincipalKind
    scopes: frozenset[str]
    display_name: str | None = None
    authentication: PrincipalAuthentication = "anonymous"
    session_id: str | None = None
    # Version the token was minted at; compared with the server's value, never trusted for roles.
    authz_ver: int | None = None
    # Discord Private channel id: narrows personal memory only; the tenant stays the guild.
    memory_scope: str | None = None

    @property
    def is_guest(self) -> bool:
        """Anonymous sessions never get long-term memory (MEM-007)."""
        return self.authentication == "anonymous"

    def has_scope(self, scope: str) -> bool:
        return scope in self.scopes
