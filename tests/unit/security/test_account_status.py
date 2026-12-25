"""Account status is derived from two columns until a status column exists (IAM-010)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from app.domain.models.rbac import AccountStatus
from app.infrastructure.database.models.account import AccountModel
from app.infrastructure.database.repositories.authz_repository import _status_of

REQUESTED_AT = datetime(2026, 12, 26, tzinfo=UTC)


@pytest.mark.parametrize(
    ("is_active", "deletion_requested_at", "expected"),
    [
        (True, None, AccountStatus.ACTIVE),
        (False, None, AccountStatus.SUSPENDED),
        (True, REQUESTED_AT, AccountStatus.DELETED),
        (False, REQUESTED_AT, AccountStatus.DELETED),
    ],
)
def test_status_is_derived_from_the_activation_and_deletion_columns(
    is_active: bool, deletion_requested_at: datetime | None, expected: AccountStatus
) -> None:
    account = AccountModel(is_active=is_active, deletion_requested_at=deletion_requested_at)

    assert _status_of(account) is expected
