"""Account-level privacy: asking for the account to be deleted, and taking that back (P-1)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.account_deletion_wiring import get_request_account_deletion_use_case
from app.application.dependencies import get_account_auth_service, get_account_email_dispatcher
from app.application.security.account_email import AccountEmailDispatcher
from app.application.security.accounts import AccountAuthService, AccountTokenInvalidError
from app.application.usecases.request_account_deletion import (
    DeletionPendingError,
    ReauthenticationRequiredError,
    RequestAccountDeletionUseCase,
)
from app.domain.interfaces.account_erasure import AdminAccountErasureError
from app.domain.models.rbac import Permission
from app.infrastructure.database.engine import get_db_session
from app.infrastructure.logging.logger import get_logger
from app.interface.api.dependencies.errors import (
    access_denied,
    coded_error,
    require_client_header,
)
from app.interface.api.dependencies.security import require_permission
from app.interface.api.routes.auth import (
    INVALID_LINK,
    account_session_response,
    clear_refresh_cookie,
    throttle_identity,
)
from app.interface.api.routes.v2.common import Writer
from app.interface.api.schemas.auth import AccountSessionResponse, DeletionCancelRequest

log = get_logger(__name__)
router = APIRouter(tags=["Account"])
# Cancelling is a sign-in, so it lives under /api/v1/auth beside the refresh cookie.
auth_router = APIRouter(prefix="/auth", tags=["auth"])
Deletion = Annotated[
    RequestAccountDeletionUseCase, Depends(get_request_account_deletion_use_case)
]


class AccountDeletionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Guards against an accidental call; it is not a secret.
    confirm: Literal["delete my account"]
    # Required when the account has a password.
    current_password: str | None = Field(default=None, min_length=1, max_length=256)


class AccountDeletionScheduled(BaseModel):
    status: Literal["scheduled"] = "scheduled"
    erase_after: datetime


@router.post(
    "/me/account/deletion",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=AccountDeletionScheduled,
    dependencies=[Depends(require_permission(Permission.DATA_ERASE_SELF))],
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "reauth_required or no session"},
        status.HTTP_409_CONFLICT: {"description": "admin_role_active or deletion_pending"},
    },
)
async def request_account_deletion(
    body: AccountDeletionRequest,
    principal: Writer,
    background: BackgroundTasks,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    deletion: Deletion,
    dispatcher: Annotated[AccountEmailDispatcher, Depends(get_account_email_dispatcher)],
) -> JSONResponse:
    """Locks the account at once and erases it after the grace period."""
    # A linked Discord user holds the permission too, but the bot must never delete accounts.
    if principal.authentication != "account":
        raise access_denied()
    await throttle_identity("auth-account-deletion", principal.subject_id)
    account_id = UUID(principal.subject_id)
    try:
        scheduled = await deletion.execute(
            session, account_id, principal.session_id, body.current_password
        )
    except ReauthenticationRequiredError as error:
        raise coded_error(status.HTTP_401_UNAUTHORIZED, "reauth_required") from error
    except AdminAccountErasureError as error:
        raise coded_error(status.HTTP_409_CONFLICT, "admin_role_active") from error
    except DeletionPendingError as error:
        erase_after = error.erase_after.isoformat() if error.erase_after else None
        return JSONResponse(
            {"detail": {"code": "deletion_pending", "erase_after": erase_after}},
            status_code=status.HTTP_409_CONFLICT,
        )
    await session.commit()
    await deletion.forget_authority(account_id)
    if scheduled.email is not None:
        background.add_task(dispatcher.deliver, scheduled.email)
    response = JSONResponse(
        AccountDeletionScheduled(erase_after=scheduled.erase_after).model_dump(mode="json"),
        status_code=status.HTTP_202_ACCEPTED,
    )
    response.headers["Cache-Control"] = "no-store"
    clear_refresh_cookie(response)
    return response


@auth_router.post("/deletion/cancel", response_model=AccountSessionResponse)
async def cancel_account_deletion(
    body: DeletionCancelRequest,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    service: Annotated[AccountAuthService, Depends(get_account_auth_service)],
    deletion: Deletion,
) -> JSONResponse:
    """Redeem the token from a 409 sign-in: restores the account and opens a session."""
    require_client_header(request)
    try:
        issued = await service.cancel_deletion(session, body.cancel_token)
    except AccountTokenInvalidError as error:
        raise HTTPException(status_code=400, detail=INVALID_LINK) from error
    await session.commit()
    await deletion.forget_authority(issued.account.id)
    log.info("Account deletion cancelled")
    return account_session_response(issued, status.HTTP_200_OK)
