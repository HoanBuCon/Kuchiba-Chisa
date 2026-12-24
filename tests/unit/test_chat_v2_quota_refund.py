"""A turn that fails once stored stays charged; one that fails earlier is refunded (REL-007)."""

import pytest

from app.application.chat_turns import ThreadBusyError
from app.domain.interfaces.llm_provider import LLMError
from tests.unit.test_chat_v2_routes import (
    _STARTED,
    _TOKEN,
    SequencedTurns,
    _completed,
    _open_stream,
)

FAILURES = [LLMError("down"), ThreadBusyError("thread"), RuntimeError("boom")]


@pytest.mark.parametrize("error", FAILURES, ids=lambda error: type(error).__name__)
@pytest.mark.parametrize("stored", [_TOKEN, _completed(replayed=False)], ids=["token", "completed"])
async def test_a_failure_after_the_turn_is_stored_keeps_the_charge(
    monkeypatch, stored, error
) -> None:
    stream, admission = await _open_stream(monkeypatch, SequencedTurns([stored], error=error))

    frames = [frame async for frame in stream]

    assert "turn.failed" in frames[-1]
    assert admission.refunded == []


@pytest.mark.parametrize("error", FAILURES, ids=lambda error: type(error).__name__)
async def test_a_failure_before_the_turn_is_stored_refunds_once(monkeypatch, error) -> None:
    stream, admission = await _open_stream(monkeypatch, SequencedTurns([_STARTED], error=error))

    frames = [frame async for frame in stream]

    assert "turn.failed" in frames[-1]
    assert admission.refunded == ["reservation"]
