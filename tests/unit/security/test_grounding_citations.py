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
from app.domain.services.knowledge.composer import ComposedAnswer, GroundedComposer

MAGISTRATE = "Jinhsi is the magistrate of Jinzhou."
FRAME = "Em tìm được trong tư liệu gốc nè Senpai: “{quote}”"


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


def _claim(vi: str, en: str, quote: str, evidence_id: str = "lore:approved") -> dict:
    return {"evidence_id": evidence_id, "quote": quote, "claim_en": en, "claim_vi": vi}


def _answer(*claims: dict) -> dict[str, object]:
    return {
        "decision": "answer",
        "lead": "",
        "claims": list(claims),
        "closing": "",
        "sentiment": {},
    }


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
    claim = _claim("Jinhsi là quan tri huyện của Jinzhou.", MAGISTRATE, MAGISTRATE)

    result = await _compose(_LLM(_answer(claim)), [_evidence()])

    assert not result.abstained
    assert [c.evidence_id for c in result.citations] == ["lore:approved"]


async def test_model_cannot_cite_an_identifier_outside_selected_evidence() -> None:
    claim = _claim("Câu trả lời không đáng tin.", MAGISTRATE, MAGISTRATE, "lore:attacker")

    result = await _compose(_LLM(_answer(claim)), [_evidence()])

    assert result.abstained and result.text == GROUNDED_ABSTENTION
    assert result.citations == ()


async def test_model_cannot_add_citations_when_no_evidence_was_selected() -> None:
    llm = _LLM(_answer(_claim("Câu trả lời không đáng tin.", MAGISTRATE, MAGISTRATE, "lore:x")))

    result = await _compose(llm, [])

    assert result.abstained and result.citations == ()
    assert llm.calls == 0


async def test_factual_request_without_evidence_abstains_without_calling_the_model() -> None:
    llm = _LLM({"response": "Unsupported claim."})

    result = await _compose(llm, [])

    assert result.text == GROUNDED_ABSTENTION and result.status == "no_evidence"
    assert result.citations == () and llm.calls == 0


async def test_grounded_claim_is_accepted_only_when_cited_evidence_supports_it() -> None:
    llm = _LLM(
        _answer(
            _claim(
                "Jinhsi là quan tri huyện của Jinzhou.",
                "Jinhsi is magistrate of Jinzhou.",
                MAGISTRATE,
            )
        )
    )

    result = await _compose(llm, [_evidence()])

    assert result.status == "answered" and not result.abstained
    assert [c.evidence_id for c in result.citations] == ["lore:approved"]
    assert llm.last_prompt is not None
    assert llm.last_prompt.temperature == 0.0
    assert llm.last_prompt.output_contract_name == "submit_grounded_answer"


async def test_unsupported_factual_claim_is_removed_before_delivery() -> None:
    claim = _claim("Jinhsi sống ở Black Shores.", "Jinhsi lives in Black Shores.", MAGISTRATE)

    result = await _compose(_LLM(_answer(claim)), [_evidence()])

    # The unsupported paraphrase is replaced by the verbatim quote in Chisa's frame.
    assert FRAME.format(quote=MAGISTRATE) in result.text
    assert "Black Shores" not in result.text


async def test_numeric_hallucination_is_removed_before_delivery() -> None:
    quote = "Jinhsi has 1 verified title."
    claim = _claim("Jinhsi có 2 danh hiệu.", "Jinhsi has 2 verified titles.", quote)

    result = await _compose(_LLM(_answer(claim)), [_evidence(quote)])

    assert "2" not in result.text
    assert FRAME.format(quote=quote) in result.text


async def test_invalid_grounded_quote_returns_safe_abstention() -> None:
    quote = "Jinhsi rules the Black Shores."
    claim = _claim("Jinhsi cai trị Black Shores.", quote, quote)

    result = await _compose(_LLM(_answer(claim)), [_evidence()])

    assert result.abstained and result.status == "invalid_output"
    assert "Black Shores" not in result.text
    assert result.citations == ()
