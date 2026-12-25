"""Pins which model production asks DeepSeek for, and how a caller may override it."""

from __future__ import annotations

import json

import httpx
import pytest

from app.config.settings import settings
from app.domain.interfaces.llm_provider import LLMPurpose, StructuredPrompt
from app.infrastructure.llm.gateway_factory import build_llm_gateway


@pytest.fixture(autouse=True)
def _deepseek_only(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "DEEPSEEK_MODEL", "deepseek-v4-flash")
    monkeypatch.setattr(settings, "DEEPSEEK_API_KEY", "test-placeholder")
    monkeypatch.setattr(settings, "LLM_ENABLED_PROVIDERS", "deepseek")
    monkeypatch.setattr(settings, "LLM_PROVIDER", "deepseek")
    monkeypatch.setattr(settings, "LLM_FALLBACK_PROVIDERS", "")


def _recording_client(sent: list[dict]) -> httpx.AsyncClient:
    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        message = {"content": '{"ok": true}'}
        return httpx.Response(200, json={"choices": [{"message": message}]})

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def _prompt() -> StructuredPrompt:
    return StructuredPrompt(
        system="s",
        history=[],
        user_message="u",
        response_schema={"type": "object", "properties": {"ok": {"type": "boolean"}}},
        purpose=LLMPurpose.CHAT_RESPONSE,
    )


async def test_the_default_model_comes_from_settings() -> None:
    sent: list[dict] = []
    async with _recording_client(sent) as client:
        gateway = build_llm_gateway(config=settings, http_client=client)
        response = await gateway.generate(_prompt())

    assert sent[0]["model"] == response.model == "deepseek-v4-flash"
    assert "deepseek-v4-flash" in {candidate.model for candidate in gateway._providers}


async def test_a_caller_may_pass_the_model_without_touching_settings() -> None:
    sent: list[dict] = []
    async with _recording_client(sent) as client:
        gateway = build_llm_gateway(
            config=settings, http_client=client, deepseek_model="deepseek-v4-pro"
        )
        await gateway.generate(_prompt())

    assert sent[0]["model"] == "deepseek-v4-pro"
    assert "deepseek-v4-pro" in {candidate.model for candidate in gateway._providers}
    assert settings.DEEPSEEK_MODEL == "deepseek-v4-flash"
