"""SEC-RAG-001: every provider-bound v2 prompt is minimized at the LLM gateway."""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest

from app.application.llm_gateway import LLMGateway, LLMGatewayPolicy, ProviderModel
from app.domain.interfaces.llm_provider import (
    BaseLLMAdapter,
    LLMCallBudget,
    LLMCapability,
    LLMPurpose,
    LLMResponse,
    StructuredPrompt,
)
from app.domain.models.evidence import (
    Evidence,
    EvidenceAccess,
    EvidenceProvenance,
    EvidenceScore,
)

EMAIL = "jane@example.com"
PHONE = "+84 912 345 678"


class CapturingAdapter(BaseLLMAdapter):
    def __init__(self) -> None:
        self.seen: list[StructuredPrompt] = []

    async def generate(self, prompt: StructuredPrompt) -> LLMResponse:
        self.seen.append(prompt)
        return LLMResponse(raw_content="{}", parsed={}, model="m", finish_reason="stop")

    async def stream(self, prompt: StructuredPrompt) -> AsyncIterator[str]:
        self.seen.append(prompt)
        yield "{}"

    async def validate_response(self, raw: str, schema: dict[str, object]) -> dict[str, object]:
        return {}

    async def estimate_tokens(self, text: str) -> int:
        return 1


def _evidence(kind: str, text: str) -> Evidence:
    scope = "public" if kind == "lore" else "user"
    return Evidence(
        evidence_id=f"{kind}:1",
        kind=kind,
        text=text,
        provenance=EvidenceProvenance(source_id="s", source_type=kind, collection="c"),
        access=EvidenceAccess(scope=scope, subject_id=None if scope == "public" else "u1"),
        score=EvidenceScore(final=0.9),
    )


def _gateway(adapter: BaseLLMAdapter) -> LLMGateway:
    provider = ProviderModel(
        provider="primary",
        model="m",
        capabilities=frozenset(
            {LLMCapability.TEXT, LLMCapability.STRUCTURED_OUTPUT, LLMCapability.STREAMING}
        ),
        purposes=frozenset({LLMPurpose.CHAT_RESPONSE}),
        adapter=adapter,
        concurrency_limit=1,
    )
    return LLMGateway([provider], LLMGatewayPolicy(primary_provider="primary"))


def _prompt() -> StructuredPrompt:
    return StructuredPrompt(
        system=f"Thread summary: the user mailed {EMAIL}",
        history=[{"role": "user", "content": f"call me {PHONE}"}],
        user_message=f"my mail is {EMAIL}",
        response_schema={"type": "object"},
        retrieved_memories=[f"memory: {EMAIL}"],
        retrieved_lore=["public wiki line"],
        retrieved_evidence=[
            _evidence("lore", f"wiki text mentioning {EMAIL}"),
            _evidence("memory", f"user memory {EMAIL}"),
            _evidence("web", f"web page {PHONE}"),
        ],
        purpose=LLMPurpose.CHAT_RESPONSE,
        call_budget=LLMCallBudget(max_calls=2),
    )


def _assert_minimized(seen: StructuredPrompt) -> None:
    visible = " ".join(
        [
            seen.system,
            seen.user_message,
            seen.history[0]["content"],
            *map(str, seen.retrieved_memories),
            *(item.text for item in seen.retrieved_evidence if item.kind != "lore"),
        ]
    )
    assert EMAIL not in visible
    assert "912 345 678" not in visible


@pytest.mark.asyncio
async def test_generate_redacts_every_prompt_part_but_keeps_caller_copy_intact() -> None:
    adapter = CapturingAdapter()
    prompt = _prompt()

    await _gateway(adapter).generate(prompt)

    _assert_minimized(adapter.seen[0])
    assert EMAIL in prompt.user_message
    assert EMAIL in prompt.retrieved_evidence[1].text
    assert adapter.seen[0].call_budget is prompt.call_budget


@pytest.mark.asyncio
async def test_stream_redacts_the_provider_prompt() -> None:
    adapter = CapturingAdapter()

    chunks = [chunk async for chunk in _gateway(adapter).stream(_prompt())]

    assert chunks == ["{}"]
    _assert_minimized(adapter.seen[0])


@pytest.mark.asyncio
async def test_public_lore_evidence_and_evidence_ids_are_left_verbatim() -> None:
    adapter = CapturingAdapter()

    await _gateway(adapter).generate(_prompt())

    evidence = adapter.seen[0].retrieved_evidence
    assert evidence[0].text == f"wiki text mentioning {EMAIL}"
    assert [item.evidence_id for item in evidence] == ["lore:1", "memory:1", "web:1"]
