"""Pins how every provider failure is classified (R-022, AI-010)."""

from __future__ import annotations

from unittest.mock import MagicMock

import groq
import httpx
import pytest
from google.genai import errors as genai_errors

from app.application.llm_gateway import classify_llm_failure
from app.domain.interfaces.llm_provider import (
    LLMEmptyOutputError,
    LLMError,
    LLMFailureClass,
    LLMGatewayError,
    LLMInvalidResponseError,
    LLMRateLimitError,
    LLMTimeoutError,
    LLMTokenOverflowError,
    StructuredPrompt,
)
from app.infrastructure.llm.adapters.deepseek import DeepSeekAdapter
from app.infrastructure.llm.adapters.gemini import _translate_gemini_error
from app.infrastructure.llm.adapters.groq import _translate_groq_error

TIMEOUT = ("TIMEOUT", True, LLMFailureClass.TIMEOUT)
RATE = ("RATE_LIMIT", True, LLMFailureClass.RATE_LIMIT)
OVERFLOW = ("TOKEN_OVERFLOW", False, LLMFailureClass.TOKEN_OVERFLOW)
AUTH = ("AUTH_CONFIG", False, LLMFailureClass.AUTH_CONFIG)
BILLING = ("BILLING", False, LLMFailureClass.BILLING)
UNAVAILABLE = ("PROVIDER_5XX", True, LLMFailureClass.PROVIDER_5XX)
TRANSPORT = ("TRANSPORT", True, LLMFailureClass.TRANSPORT)
TOO_LARGE = ("PAYLOAD_TOO_LARGE", False, LLMFailureClass.UNKNOWN)
REJECTED = ("PROVIDER_ERROR", False, LLMFailureClass.UNKNOWN)

Expected = tuple[str, bool, LLMFailureClass]


def _assert_classified(error: LLMError, expected: Expected) -> None:
    assert (error.code, error.retryable, classify_llm_failure(error)) == expected


def _gemini(
    status: int, message: str = "failed", reason: str | None = None
) -> genai_errors.APIError:
    body = {"code": status, "message": message, "status": reason}
    return genai_errors.APIError(status, {"error": body})


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (_gemini(402), BILLING),
        (_gemini(429), RATE),
        # Google also answers an exhausted quota with 403, and says so in the status field.
        (_gemini(403, reason="RESOURCE_EXHAUSTED"), RATE),
        (_gemini(403, "quota exceeded", "PERMISSION_DENIED"), AUTH),
        (_gemini(401), AUTH),
        (_gemini(403), AUTH),
        (_gemini(400, "API key not valid"), AUTH),
        (_gemini(400, "context_length exceeded"), OVERFLOW),
        (_gemini(400, "input token limit exceeded"), OVERFLOW),
        (_gemini(400), TRANSPORT),
        (_gemini(413), TRANSPORT),
        (_gemini(500), UNAVAILABLE),
        (_gemini(502), UNAVAILABLE),
        (_gemini(503), UNAVAILABLE),
        (_gemini(504), UNAVAILABLE),
        (_gemini(504, "upstream request timeout"), UNAVAILABLE),
        (_gemini(500, "daily quota lookup failed"), UNAVAILABLE),
        (_gemini(501), UNAVAILABLE),
        (_gemini(401, "request timeout"), AUTH),
        (_gemini(429, "token limit"), RATE),
        (TimeoutError("timeout"), TIMEOUT),
        (httpx.ReadTimeout("timed out"), TIMEOUT),
        (TimeoutError(), TIMEOUT),
        (RuntimeError("rate_limit"), RATE),
        (RuntimeError("429"), RATE),
        (RuntimeError("quota"), RATE),
        (RuntimeError("UNAUTHENTICATED"), AUTH),
        (RuntimeError("503"), UNAVAILABLE),
        (RuntimeError("boom"), TRANSPORT),
    ],
    ids=repr,
)
def test_gemini_failures(error: Exception, expected: Expected) -> None:
    _assert_classified(_translate_gemini_error(error), expected)


_REQUEST = httpx.Request("POST", "https://api.groq.com/x")


def _groq(status: int, code: str = "failed", message: str = "failed") -> groq.APIStatusError:
    body = {"error": {"message": message, "code": code}}
    return groq.APIStatusError(
        f"Error code: {status} - {body}",
        response=httpx.Response(status, request=_REQUEST),
        body=body,
    )


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (_groq(402), BILLING),
        (_groq(429), RATE),
        (_groq(401), AUTH),
        (_groq(403), AUTH),
        (_groq(400, "context_length_exceeded"), OVERFLOW),
        (_groq(400, message="token limit reached"), OVERFLOW),
        (_groq(400), TRANSPORT),
        (_groq(404), TRANSPORT),
        (_groq(413), TOO_LARGE),
        # Groq reports a tokens-per-minute overrun as 413 with a rate-limit code.
        (_groq(413, "rate_limit_exceeded"), RATE),
        (_groq(500), UNAVAILABLE),
        (_groq(501), UNAVAILABLE),
        (_groq(502), UNAVAILABLE),
        (_groq(503), UNAVAILABLE),
        (_groq(504), UNAVAILABLE),
        (_groq(504, message="gateway timeout"), UNAVAILABLE),
        (_groq(503, message="token limit"), UNAVAILABLE),
        (groq.APITimeoutError(request=_REQUEST), TIMEOUT),
        (httpx.ReadTimeout("timed out"), TIMEOUT),
        (groq.APIConnectionError(request=_REQUEST), TRANSPORT),
        (RuntimeError("request timeout"), TIMEOUT),
        (RuntimeError("rate_limit"), RATE),
        (RuntimeError("unauthorized"), AUTH),
        (RuntimeError("invalid api key"), AUTH),
        (RuntimeError("context_length"), OVERFLOW),
        (RuntimeError("payload too large"), TOO_LARGE),
        (RuntimeError("502"), UNAVAILABLE),
        (RuntimeError("boom"), TRANSPORT),
    ],
    ids=repr,
)
def test_groq_failures(error: Exception, expected: Expected) -> None:
    _assert_classified(_translate_groq_error(error), expected)


@pytest.mark.parametrize(
    ("status", "expected"),
    [(401, AUTH), (403, AUTH), (429, RATE), (503, UNAVAILABLE)],
)
def test_groq_plain_text_body_failures(status: int, expected: Expected) -> None:
    # The SDK uses a non-JSON body as the whole message, so only the field carries the status.
    error = groq.APIStatusError(
        "upstream failed", response=httpx.Response(status, request=_REQUEST), body=None
    )

    _assert_classified(_translate_groq_error(error), expected)


def _prompt() -> StructuredPrompt:
    return StructuredPrompt(system="s", history=[], user_message="hi", response_schema={})


async def _deepseek_error(handler: httpx.MockTransport, *, streaming: bool) -> LLMError:
    async with httpx.AsyncClient(transport=handler) as client:
        adapter = DeepSeekAdapter(http_client=client)
        with pytest.raises(LLMError) as raised:
            if streaming:
                async for _ in adapter.stream(_prompt()):
                    pass
            else:
                await adapter.generate(_prompt())
    return raised.value


@pytest.mark.parametrize(
    ("status", "generated", "streamed"),
    [
        (400, REJECTED, REJECTED),
        (401, AUTH, AUTH),
        (402, BILLING, BILLING),
        (403, AUTH, AUTH),
        (404, REJECTED, REJECTED),
        (413, TOO_LARGE, TOO_LARGE),
        (429, RATE, RATE),
        (500, UNAVAILABLE, UNAVAILABLE),
        (501, UNAVAILABLE, UNAVAILABLE),
        (503, UNAVAILABLE, UNAVAILABLE),
    ],
)
@pytest.mark.asyncio
async def test_deepseek_status_failures(
    status: int, generated: Expected, streamed: Expected
) -> None:
    transport = httpx.MockTransport(lambda _: httpx.Response(status))

    _assert_classified(await _deepseek_error(transport, streaming=False), generated)
    _assert_classified(await _deepseek_error(transport, streaming=True), streamed)


@pytest.mark.parametrize(
    ("failure", "expected"),
    [(httpx.ReadTimeout("slow"), TIMEOUT), (httpx.ConnectError("down"), TRANSPORT)],
    ids=repr,
)
@pytest.mark.parametrize("streaming", [False, True])
@pytest.mark.asyncio
async def test_deepseek_transport_failures(
    failure: Exception, expected: Expected, streaming: bool
) -> None:
    transport = httpx.MockTransport(MagicMock(side_effect=failure))

    _assert_classified(await _deepseek_error(transport, streaming=streaming), expected)


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (LLMTimeoutError(), LLMFailureClass.TIMEOUT),
        (TimeoutError(), LLMFailureClass.TIMEOUT),
        (LLMRateLimitError(), LLMFailureClass.RATE_LIMIT),
        (LLMEmptyOutputError(), LLMFailureClass.EMPTY_OUTPUT),
        (LLMInvalidResponseError("bad"), LLMFailureClass.INVALID_RESPONSE),
        (LLMTokenOverflowError(), LLMFailureClass.TOKEN_OVERFLOW),
        (
            LLMGatewayError("open", failure_class=LLMFailureClass.CIRCUIT_OPEN),
            LLMFailureClass.CIRCUIT_OPEN,
        ),
        (LLMError("uncoded"), LLMFailureClass.TRANSPORT),
        (LLMError("uncoded", retryable=False), LLMFailureClass.UNKNOWN),
        (RuntimeError("boom"), LLMFailureClass.UNKNOWN),
    ],
    ids=repr,
)
def test_gateway_classification(error: BaseException, expected: LLMFailureClass) -> None:
    assert classify_llm_failure(error) is expected


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (LLMTimeoutError(), "TIMEOUT"),
        (LLMRateLimitError(), "RATE_LIMIT"),
        (LLMTokenOverflowError(), "TOKEN_OVERFLOW"),
        (LLMInvalidResponseError("bad"), "INVALID_JSON"),
        (LLMEmptyOutputError(), "EMPTY_OUTPUT"),
        (LLMGatewayError("open", failure_class=LLMFailureClass.CIRCUIT_OPEN), "CIRCUIT_OPEN"),
    ],
    ids=repr,
)
def test_error_codes_keep_their_wire_strings(error: LLMError, code: str) -> None:
    assert f"{error.code}" == code
