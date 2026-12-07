"""SEC-03 leakage and retention regressions for observability telemetry."""

from __future__ import annotations

import io
import json
import logging
import pytest

from app.domain.context import enable_clean_log
from app.domain.interfaces.llm_provider import LLMResponse, StructuredPrompt
from app.infrastructure.logging.llm_logger import (
    LLMTelemetryFormatter,
    llm_telemetry_logger,
    log_llm_transaction,
)


@pytest.mark.asyncio
async def test_llm_jsonl_telemetry_excludes_prompt_output_history_and_reasoning() -> None:
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(LLMTelemetryFormatter())
    llm_telemetry_logger.addHandler(handler)
    token = enable_clean_log.set(True)
    try:
        await log_llm_transaction(
            StructuredPrompt(
                system="SYSTEM_CANARY_DO_NOT_STORE",
                user_message="USER_CANARY_DO_NOT_STORE",
                history=[{"role": "user", "content": "HISTORY_CANARY_DO_NOT_STORE"}],
                response_schema={"type": "object"},
            ),
            LLMResponse(
                raw_content="RESPONSE_CANARY_DO_NOT_STORE",
                parsed={"response": "RESPONSE_CANARY_DO_NOT_STORE"},
                reasoning_content="REASONING_CANARY_DO_NOT_STORE",
                input_tokens=10,
                output_tokens=5,
                model="test-model",
            ),
        )
    finally:
        enable_clean_log.reset(token)
        llm_telemetry_logger.removeHandler(handler)

    telemetry = stream.getvalue()
    for canary in (
        "SYSTEM_CANARY_DO_NOT_STORE",
        "USER_CANARY_DO_NOT_STORE",
        "HISTORY_CANARY_DO_NOT_STORE",
        "RESPONSE_CANARY_DO_NOT_STORE",
        "REASONING_CANARY_DO_NOT_STORE",
    ):
        assert canary not in telemetry
    payload = json.loads(telemetry)
    assert payload["event_type"] == "llm_generation"
    assert payload["prompt_tokens"] == 10
    assert payload["completion_tokens"] == 5
    assert payload["has_reasoning"] is True

