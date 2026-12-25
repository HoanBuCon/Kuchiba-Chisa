"""How a proven sign-in to an account awaiting deletion is answered."""

from __future__ import annotations

from fastapi import status
from fastapi.responses import JSONResponse

from app.application.security.accounts import AccountPendingDeletionError


def pending_deletion_params(pending: AccountPendingDeletionError) -> dict[str, str]:
    """Empty once erasure has started and the request can no longer be cancelled."""
    if pending.cancel_token is None or pending.erase_after is None:
        return {}
    return {
        "cancel_token": pending.cancel_token,
        "erase_after": pending.erase_after.isoformat(),
    }


def pending_deletion_response(pending: AccountPendingDeletionError) -> JSONResponse:
    params = pending_deletion_params(pending)
    detail = {
        "code": "account_pending_deletion",
        "cancel_token": params.get("cancel_token"),
        "erase_after": params.get("erase_after"),
    }
    response = JSONResponse(status_code=status.HTTP_409_CONFLICT, content={"detail": detail})
    response.headers["Cache-Control"] = "no-store"
    return response
