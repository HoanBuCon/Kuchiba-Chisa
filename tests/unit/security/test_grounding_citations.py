"""RAG-06 regressions for evidence-bound citations at the v2 Composer boundary."""

from __future__ import annotations

from uuid import uuid4

from app.domain.entities.emotion import EmotionState
from app.domain.interfaces.llm_provider import LLMCallBudget, LLMResponse, StructuredPrompt
from app.domain.models.evidence import (
    Evidence,
    EvidenceAccess,
    EvidenceProvenance,
    EvidenceScore,
)
from app.domain.services.chisa_voice import GROUNDED_ABSTENTION
from app.domain.services.context_builder import ContextBuilder
from app.domain.services.knowledge.composer import (
    LORE_TEMPERATURE,
    ComposedAnswer,
    GroundedComposer,
)

MAGISTRATE = "Jinhsi is the magistrate of Jinzhou."


def _evidence(text: str = MAGISTRATE) -> Evidence:
    return Evidence(
        evidence_id="lore:approved",
        kind="lore",
        text=text,
        provenance=EvidenceProvenance(
            source_id="approved", source_type="wiki", collection="character_lore"
        ),
        access=EvidenceAccess(scope="public"),
        score=EvidenceScore(final=0.9),
    )


class _LLM:
    def __init__(self, parsed: dict[str, object]) -> None:
        self._parsed = parsed
        self.calls = 0
        self.last_prompt: StructuredPrompt | None = None

    async def generate(self, prompt: StructuredPrompt) -> LLMResponse:
        self.calls += 1
        self.last_prompt = prompt
        return LLMResponse(raw_content="{}", parsed=self._parsed)


def _reply(text: str) -> dict[str, object]:
    return {"response": text, "sentiment": {}}


async def _compose(llm: _LLM, evidence: list[Evidence]) -> ComposedAnswer:
    return await GroundedComposer(llm, ContextBuilder()).compose(
        "Jinhsi là ai?",
        evidence,
        emotion=EmotionState(user_id=uuid4()),
        history=[],
        memories=[],
        summary=None,
        budget=LLMCallBudget(max_calls=2),
    )


async def test_valid_server_evidence_citation_reaches_the_answer() -> None:
    llm = _LLM(_reply("Jinhsi là quan tri huyện của Jinzhou [1]."))

    result = await _compose(llm, [_evidence()])

    assert not result.abstained
    assert [c.evidence_id for c in result.citations] == ["lore:approved"]


async def test_model_cannot_cite_a_number_outside_the_given_sources() -> None:
    llm = _LLM(_reply("Jinhsi là quan tri huyện của Jinzhou [1] [7]."))

    result = await _compose(llm, [_evidence()])

    assert "[7]" not in result.text
    assert [c.evidence_id for c in result.citations] == ["lore:approved"]


async def test_model_cannot_add_citations_when_no_evidence_was_selected() -> None:
    llm = _LLM(_reply("Câu trả lời không đáng tin [1]."))

    result = await _compose(llm, [])

    assert result.abstained and result.citations == ()
    assert llm.calls == 0


async def test_factual_request_without_evidence_abstains_without_calling_the_model() -> None:
    llm = _LLM({"response": "Unsupported claim."})

    result = await _compose(llm, [])

    assert result.text == GROUNDED_ABSTENTION and result.status == "no_evidence"
    assert result.citations == () and llm.calls == 0


async def test_grounded_answer_is_delivered_with_the_lore_prompt_settings() -> None:
    llm = _LLM(_reply("Jinhsi là magistrate của Jinzhou [1]."))

    result = await _compose(llm, [_evidence()])

    assert result.status == "answered" and not result.abstained
    assert [c.evidence_id for c in result.citations] == ["lore:approved"]
    assert llm.last_prompt is not None
    assert llm.last_prompt.temperature == LORE_TEMPERATURE


async def test_unsupported_factual_claim_is_removed_before_delivery() -> None:
    reply = "Jinhsi là magistrate của Jinzhou [1]. Cô ấy sống ở Black Shores [1]."

    result = await _compose(_LLM(_reply(reply)), [_evidence()])

    assert "Black Shores" not in result.text
    assert "magistrate" in result.text


async def test_numeric_hallucination_is_removed_before_delivery() -> None:
    quote = "Jinhsi has 1 verified title."

    result = await _compose(
        _LLM(_reply("Jinhsi có 1 danh hiệu [1]. Cô ấy có 2 danh hiệu khác [1].")),
        [_evidence(quote)],
    )

    assert "2" not in result.text
    assert "1 danh hiệu" in result.text
