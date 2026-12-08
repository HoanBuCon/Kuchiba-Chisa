"""HTTP adapter for the Turnstile human check (token in the X-Turnstile-Token header)."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, HTTPException, Request, status

from app.application.dependencies import get_human_check
from app.domain.interfaces.human_check import IHumanCheck
from app.interface.middlewares.client_ip import trusted_client_ip

TURNSTILE_TOKEN_HEADER = "X-Turnstile-Token"
HUMAN_CHECK_ERROR_CODE = "human_check_failed"
ERROR_CODE_HEADER = "X-Error-Code"
HUMAN_CHECK_FAILED = "Không xác minh được bạn là người thật. Hãy thử lại."

HumanCheck = Annotated[IHumanCheck, Depends(get_human_check)]


async def enforce_human_check(request: Request, check: IHumanCheck) -> None:
    """Raise 403 `human_check_failed` unless the request carries a valid Turnstile token."""
    token = request.headers.get(TURNSTILE_TOKEN_HEADER)
    if await check.verify(token, trusted_client_ip(request)):
        return
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail=HUMAN_CHECK_FAILED,
        headers={ERROR_CODE_HEADER: HUMAN_CHECK_ERROR_CODE},
    )


async def require_human(request: Request, check: HumanCheck) -> None:
    """Route dependency for endpoints that always need the check while it is enabled."""
    await enforce_human_check(request, check)
