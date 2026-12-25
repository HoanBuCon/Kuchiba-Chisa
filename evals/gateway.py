"""LLM access for the eval suites: always the project gateway (STD-AI-001)."""

from __future__ import annotations

import threading
from typing import Protocol

import httpx

from app.config.settings import settings
from app.domain.interfaces.llm_provider import LLMResponse, StructuredPrompt
from app.infrastructure.llm.gateway_factory import build_llm_gateway

HTTP_TIMEOUT_SECONDS = 90
# Owner chose flash on 2026-12-10 for cost; the 20% hand-read sample offsets self-preference.
JUDGE_MODEL = "deepseek-v4-flash"
_MODEL_OVERRIDE = threading.Lock()


class Generator(Protocol):
    """What the suites need from the gateway; tests pass a fake with no network."""

    async def generate(self, prompt: StructuredPrompt) -> LLMResponse: ...


def build_gateway(http_client: httpx.AsyncClient, model: str | None = None) -> Generator:
    """The adapter reads its model from global settings when built, so a config copy is ignored."""
    with _MODEL_OVERRIDE:
        configured = settings.DEEPSEEK_MODEL
        settings.DEEPSEEK_MODEL = model or configured
        try:
            return build_llm_gateway(config=settings, http_client=http_client)
        finally:
            settings.DEEPSEEK_MODEL = configured
