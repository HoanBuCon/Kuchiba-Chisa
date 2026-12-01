"""Admin sign-in (password + TOTP) and sign-out on the separate Admin session (SEC-ADM-003).

The session lives in its own ``SameSite=Strict`` cookie scoped to the Admin path. Every write
must also carry the custom client header and the CSRF token returned at sign-in, so a foreign
page can neither send the cookie nor forge the header.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from app.application.security.admin_mfa_service import InvalidMfaCodeError, MfaLockedError
from app.application.security.admin_session_service import (
    AdminLoginRejectedError,
    IssuedAdminSession,
    MfaCodeRequiredError,
    MfaEnrollmentRequiredError,
)
from app.config.settings import settings
from app.domain.models.admin_session import IDLE_TTL
from app.infrastructure.logging.logger import get_logger
from app.interface.api.dependencies.security import (
    ADMIN_COOKIE,
    ADMIN_COOKIE_PATH,
    CLIENT_HEADER,
    AdminSession,
    AdminSessionServiceDep,
    DbSession,
)
from app.interface.api.routes.auth import throttle_identity

log = get_logger(__name__)
router = APIRouter(prefix="/admin/session", tags=["Admin session"])

MAX_EMAIL_CHARS = 320
MAX_PASSWORD_CHARS = 1024
MAX_CODE_CHARS = 32
LOGIN_THROTTLE_BUCKET = "admin-login"


class AdminLoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=MAX_EMAIL_CHARS)
    password: str = Field(min_length=1, max_length=MAX_PASSWORD_CHARS)
    # A TOTP code, or a recovery code when ``recovery`` is true.
    code: str | None = Field(default=None, min_length=1, max_length=MAX_CODE_CHARS)
    recovery: bool = False


class AdminSessionView(BaseModel):
    csrf_token: str
    expires_in: int
    idle_timeout_seconds: int
    # True for the bootstrap session, which may only enroll the first TOTP factor.
    enrollment_only: bool


def _error(status_code: int, code: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code})


def _require_client_header(request: Request) -> None:
    if request.headers.get(CLIENT_HEADER) != "web":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")


def _session_response(issued: IssuedAdminSession) -> JSONResponse:
    lifetime = int((issued.record.expires_at - issued.record.created_at).total_seconds())
    body = AdminSessionView(
        csrf_token=issued.csrf_token,
        expires_in=lifetime,
        idle_timeout_seconds=int(IDLE_TTL.total_seconds()),
        enrollment_only=issued.record.enrollment_only,
    )
    response = JSONResponse(content=body.model_dump())
    response.headers["Cache-Control"] = "no-store"
    response.set_cookie(
        ADMIN_COOKIE,
        issued.token,
        max_age=lifetime,
        httponly=True,
        secure=settings.AUTH_COOKIE_SECURE,
        samesite="strict",
        path=ADMIN_COOKIE_PATH,
    )
    return response


@router.post("/login", response_model=AdminSessionView)
async def login(
    body: AdminLoginRequest,
    request: Request,
    service: AdminSessionServiceDep,
    session: DbSession,
) -> JSONResponse:
    _require_client_header(request)
    await throttle_identity(LOGIN_THROTTLE_BUCKET, body.email.strip().lower())
    try:
        issued = await service.login(
            session, body.email, body.password, body.code, recovery=body.recovery
        )
    except AdminLoginRejectedError as error:
        log.info("Admin sign-in rejected")
        raise _error(status.HTTP_401_UNAUTHORIZED, "invalid_credentials") from error
    except MfaCodeRequiredError as error:
        raise _error(status.HTTP_401_UNAUTHORIZED, "mfa_code_required") from error
    except MfaEnrollmentRequiredError as error:
        log.info("Admin sign-in refused", reason_code="mfa_enrollment_required")
        raise _error(status.HTTP_403_FORBIDDEN, "mfa_enrollment_required") from error
    except InvalidMfaCodeError as error:
        raise _error(status.HTTP_401_UNAUTHORIZED, "invalid_mfa_code") from error
    except MfaLockedError as error:
        raise _error(status.HTTP_429_TOO_MANY_REQUESTS, "mfa_locked") from error
    await session.commit()
    log.info("Admin sign-in succeeded", enrollment_only=issued.record.enrollment_only)
    return _session_response(issued)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    record: AdminSession, service: AdminSessionServiceDep, session: DbSession
) -> JSONResponse:
    await service.revoke(session, record.id)
    await session.commit()
    response = JSONResponse(content=None, status_code=status.HTTP_204_NO_CONTENT)
    response.delete_cookie(
        ADMIN_COOKIE,
        path=ADMIN_COOKIE_PATH,
        httponly=True,
        secure=settings.AUTH_COOKIE_SECURE,
        samesite="strict",
    )
    return response
