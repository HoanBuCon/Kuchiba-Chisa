"""Admin session lifetime rules, kept apart from chat sessions (SEC-ADM-003, SEC-ADM-004)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from app.domain.models.rbac import Role, RoleAssignment

# Fixed by the SRS (SEC-ADM-003): a session never outlives 8 hours or 30 idle minutes.
ABSOLUTE_TTL = timedelta(hours=8)
IDLE_TTL = timedelta(minutes=30)
# A password-only bootstrap session may do nothing but enroll the first TOTP factor.
ENROLLMENT_TTL = timedelta(minutes=30)
# How long after the CLI grant an Admin without a factor may still open an enrollment session.
BOOTSTRAP_WINDOW = timedelta(hours=24)
CLI_ACTOR_PREFIX = "cli:"

SCOPE_ADMIN = "admin:session"
SCOPE_ENROLLMENT = "admin:enrollment"


@dataclass(frozen=True, slots=True)
class AdminSessionRecord:
    id: uuid.UUID
    account_id: uuid.UUID
    # SHA-256 of the cookie secret and of the CSRF secret; neither secret is stored.
    token_hash: str
    csrf_hash: str
    authz_ver: int
    enrollment_only: bool
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime
    revoked_at: datetime | None = None

    def is_active(self, now: datetime) -> bool:
        return (
            self.revoked_at is None
            and now < self.expires_at
            and now - self.last_seen_at <= IDLE_TTL
        )


def bootstrap_window_open(assignments: tuple[RoleAssignment, ...], now: datetime) -> bool:
    """True while the account holds an Admin role granted by the CLI recently enough."""
    return any(
        assignment.role is Role.ADMIN
        and assignment.is_active(now)
        and assignment.granted_by.startswith(CLI_ACTOR_PREFIX)
        and now - assignment.granted_at <= BOOTSTRAP_WINDOW
        for assignment in assignments
    )
