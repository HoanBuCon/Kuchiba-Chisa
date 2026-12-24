from __future__ import annotations

from http import HTTPStatus

from app.domain.interfaces.llm_provider import LLMError, LLMErrorCode, LLMRateLimitError
from app.infrastructure.llm.adapters.billing import HTTP_PAYMENT_REQUIRED, billing_exhausted_error


def auth_error(provider: str) -> LLMError:
    return LLMError(
        f"{provider} authentication failed", retryable=False, code=LLMErrorCode.AUTH_CONFIG
    )


def unavailable_error(provider: str) -> LLMError:
    return LLMError(
        f"{provider} provider unavailable", retryable=True, code=LLMErrorCode.PROVIDER_5XX
    )


def error_for_status(provider: str, status: int) -> LLMError | None:
    """Translate a status that means the same for every provider, else None."""
    if status == HTTP_PAYMENT_REQUIRED:
        return billing_exhausted_error(provider)
    if status == HTTPStatus.TOO_MANY_REQUESTS:
        return LLMRateLimitError()
    if status in (HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN):
        return auth_error(provider)
    if 500 <= status < 600:
        return unavailable_error(provider)
    return None
