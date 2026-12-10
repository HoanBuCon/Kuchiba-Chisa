"""One prompt's content failure must not open the breaker or fail the turn (REL-001, ADV-009)."""

from __future__ import annotations

from uuid import uuid4

import pytest

from app.application.llm_gateway import BreakerState
from app.domain.entities.emotion import EmotionState
from app.domain.interfaces.llm_provider import (
    BaseLLMAdapter,
    LLMCallBudget,
    LLMEmptyOutputError,
    LLMFailureClass,
    LLMGatewayError,
    LLMGatewayStatus,
    LLMInvalidResponseError,
    LLMPurpose,
    LLMResponse,
    LLMTimeoutError,
    LLMTokenOverflowError,
)
from app.domain.services.chisa_voice import TURN_FAILED
from app.domain.services.context_builder import ContextBuilder
from app.domain.services.knowledge.composer import GroundedComposer
from app.infrastructure.llm.adapters.deepseek import DeepSeekAdapter
from tests.unit.knowledge.test_composer import _evidence
from tests.unit.test_be02_llm_gateway import (
    FakeAdapter,
    _gateway,
    _prompt,
    _provider,
    _response,
)

pytestmark = pytest.mark.asyncio


def _state(gateway) -> BreakerState:
    return gateway.breaker_state("primary", "primary-model", LLMPurpose.CHAT_RESPONSE)


@pytest.mark.parametrize(
    "error",
    [LLMInvalidResponseError("bad"), LLMEmptyOutputError(), LLMTokenOverflowError()],
)
async def test_content_failures_never_open_the_breaker(error) -> None:
    adapter = FakeAdapter([error] * 5)
    gateway = _gateway([_provider("primary", adapter)], threshold=3, retry_limit=0)

    for _ in range(4):
        outcome = await gateway.execute(_prompt())
        assert outcome.status is not LLMGatewayStatus.SUCCESS

    assert _state(gateway) is BreakerState.CLOSED
    assert adapter.calls == 4


async def test_a_good_call_still_goes_through_after_content_failures() -> None:
    adapter = FakeAdapter([LLMEmptyOutputError()] * 3 + [_response("primary-model")])
    gateway = _gateway([_provider("primary", adapter)], threshold=3, retry_limit=0)

    for _ in range(3):
        await gateway.execute(_prompt())
    outcome = await gateway.execute(_prompt())

    assert outcome.status is LLMGatewayStatus.SUCCESS


async def test_three_timeouts_still_open_the_breaker() -> None:
    adapter = FakeAdapter([LLMTimeoutError()] * 3)
    gateway = _gateway([_provider("primary", adapter)], threshold=3, retry_limit=0)

    for _ in range(3):
        await gateway.execute(_prompt())

    assert _state(gateway) is BreakerState.OPEN


async def test_an_empty_output_is_classified_apart_from_invalid_json() -> None:
    gateway = _gateway([_provider("primary", FakeAdapter([LLMEmptyOutputError()]))], retry_limit=0)

    outcome = await gateway.execute(_prompt())

    assert outcome.failure_class is LLMFailureClass.EMPTY_OUTPUT


async def test_an_empty_output_is_retried_once_when_the_budget_allows() -> None:
    adapter = FakeAdapter([LLMEmptyOutputError(), _response("primary-model")])
    gateway = _gateway([_provider("primary", adapter)], retry_limit=1)

    outcome = await gateway.execute(_prompt(budget=LLMCallBudget(max_calls=2)))

    assert outcome.status is LLMGatewayStatus.SUCCESS
    assert adapter.calls == 2


async def test_an_empty_output_is_not_retried_past_the_call_budget() -> None:
    adapter = FakeAdapter([LLMEmptyOutputError(), _response("primary-model")])
    gateway = _gateway([_provider("primary", adapter)], retry_limit=1)

    outcome = await gateway.execute(_prompt(budget=LLMCallBudget(max_calls=1)))

    assert outcome.failure_class is LLMFailureClass.EMPTY_OUTPUT
    assert adapter.calls == 1


async def test_deepseek_whitespace_content_is_an_empty_output() -> None:
    with pytest.raises(LLMEmptyOutputError):
        await DeepSeekAdapter(http_client=None).validate_response(" \n\t ", {"type": "object"})


class _Failing(BaseLLMAdapter):
    def __init__(self, error: Exception) -> None:
        self.error = error

    async def generate(self, prompt) -> LLMResponse:
        raise self.error

    async def stream(self, prompt):
        raise self.error
        yield ""

    async def validate_response(self, raw, schema):
        return {}

    async def estimate_tokens(self, text: str) -> int:
        return 1


def _composer(failure: LLMFailureClass) -> GroundedComposer:
    error = LLMGatewayError("x", failure_class=failure)
    return GroundedComposer(_Failing(error), ContextBuilder())


async def test_an_empty_companion_reply_ends_in_the_fallback_without_sentiment() -> None:
    composer = _composer(LLMFailureClass.EMPTY_OUTPUT)

    result = await composer.compose_companion(
        "Đồ ngốc.",
        emotion=EmotionState(user_id=uuid4()),
        history=[],
        memories=[],
        summary=None,
        budget=LLMCallBudget(max_calls=1),
    )

    assert (result.text, result.abstained, result.status) == (TURN_FAILED, True, "empty_output")
    assert not result.sentiment


async def test_a_provider_outage_still_fails_the_turn() -> None:
    composer = _composer(LLMFailureClass.TIMEOUT)

    with pytest.raises(LLMGatewayError):
        await composer.compose_companion(
            "Chào em.",
            emotion=EmotionState(user_id=uuid4()),
            history=[],
            memories=[],
            summary=None,
            budget=LLMCallBudget(max_calls=1),
        )


async def test_an_empty_lore_reply_abstains_instead_of_failing() -> None:
    composer = _composer(LLMFailureClass.EMPTY_OUTPUT)

    result = await composer.compose(
        "Chisa là ai?",
        [_evidence()],
        emotion=EmotionState(user_id=uuid4()),
        history=[],
        memories=[],
        summary=None,
        budget=LLMCallBudget(max_calls=1),
    )

    assert result.abstained and result.status == "empty_output"
