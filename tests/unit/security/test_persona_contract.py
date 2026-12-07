"""Chisa persona contract on every response path (frozen prompts, grounded, fallback)."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from uuid import uuid4

import pytest

from app.domain.entities.emotion import EmotionState
from app.domain.interfaces.llm_provider import LLMCallBudget, LLMResponse
from app.domain.models.evidence import (
    Evidence,
    EvidenceAccess,
    EvidenceProvenance,
    EvidenceScore,
)
from app.domain.services import chisa_voice
from app.domain.services.chisa_voice import GROUNDED_ABSTENTION, TURN_FAILED
from app.domain.services.context_builder import ContextBuilder
from app.domain.services.knowledge.composer import GroundedComposer

ROOT = Path(__file__).resolve().parents[3]

# Frozen protected prompt provenance (reports/TD025_Lore_Answer_Cache_Verification.md).
FROZEN_PROMPT_BLOBS = {
    "app/domain/services/context_builder.py": "daa215504541d1dc2cc6b4c110aed5de685cee3a",
    "app/domain/services/persona_loader.py": "543fca426ad8cb29ed191c35bf1de04305ed6640",
}
# A generic assistant voice ("mình" for self, "bạn" for the user) violates the frozen
# addressing rule: Chisa calls herself "Em" and the user "Senpai".
GENERIC_VOICE = re.compile(r"(?<!\w)(mình|bạn)(?!\w)", re.IGNORECASE)
FRAME_PREFIX = "Em tìm được trong tư liệu gốc nè Senpai:"


def _git_blob_id(path: Path) -> str:
    content = path.read_bytes().replace(b"\r\n", b"\n")  # git stores LF
    return hashlib.sha1(b"blob %d\0" % len(content) + content).hexdigest()


def _assert_chisa_voice(text: str) -> None:
    assert "Senpai" in text, text
    assert not GENERIC_VOICE.search(text), text


def _lore(evidence_id: str, text: str) -> Evidence:
    return Evidence(
        evidence_id=evidence_id,
        kind="lore",
        text=text,
        provenance=EvidenceProvenance(
            source_id="https://w/Rover",
            source_type="canon",
            collection="lore_canon",
            source_version="v1",
            source_revision=1,
            page_id=1,
        ),
        access=EvidenceAccess(scope="public"),
        score=EvidenceScore(final=1.0),
    )


class _LLM:
    def __init__(self, parsed: dict) -> None:
        self.parsed = parsed
        self.calls = 0

    async def generate(self, _prompt) -> LLMResponse:
        self.calls += 1
        return LLMResponse(raw_content="{}", parsed=self.parsed)


def _claim(vi: str, quote: str, evidence_id: str) -> dict:
    return {"evidence_id": evidence_id, "quote": quote, "claim_en": quote, "claim_vi": vi}


def _answer(*claims: dict) -> dict:
    return {
        "decision": "answer",
        "lead": "",
        "claims": list(claims),
        "closing": "",
        "sentiment": {},
    }


async def _compose(llm: _LLM, evidence: list[Evidence]):
    return await GroundedComposer(llm, ContextBuilder()).compose(
        "rover là ai",
        evidence,
        emotion=EmotionState(user_id=uuid4()),
        history=[],
        memories=[],
        summary=None,
        budget=LLMCallBudget(max_calls=2),
    )


# ── Grounded lore path ("rover là ai") on the v2 Composer ───────────────


async def test_unverifiable_paraphrase_is_presented_in_chisa_voice_with_unaltered_quote() -> None:
    quote = "Rover is the main protagonist of Wuthering Waves."
    llm = _LLM(_answer(_claim("Ragunna là nhân vật chính, mất hết ký ức.", quote, "lore:rover")))

    result = await _compose(llm, [_lore("lore:rover", quote)])

    assert result.text.startswith(FRAME_PREFIX)
    assert f"“{quote}”" in result.text  # the quote itself is never altered
    _assert_chisa_voice(result.text)
    assert [c.evidence_id for c in result.citations] == ["lore:rover"]


async def test_lore_answer_reaches_user_in_chisa_voice_after_all_checks() -> None:
    text = "Rover is a Resonator."
    llm = _LLM(_answer(_claim("Rover là một Resonator đó Senpai.", text, "lore:a")))

    result = await _compose(llm, [_lore("lore:a", text)])

    assert not result.abstained
    _assert_chisa_voice(result.text)
    assert [c.evidence_id for c in result.citations] == ["lore:a"]


# ── Abstention (insufficient evidence) ──────────────────────────────────


def test_abstention_text_follows_addressing_rules() -> None:
    _assert_chisa_voice(GROUNDED_ABSTENTION)
    assert "chưa có đủ bằng chứng" in GROUNDED_ABSTENTION


async def test_insufficient_evidence_abstains_in_chisa_voice_without_calling_model() -> None:
    llm = _LLM({"response": "Unsupported claim."})

    result = await _compose(llm, [])

    assert result.text == GROUNDED_ABSTENTION and result.abstained
    _assert_chisa_voice(result.text)
    assert llm.calls == 0 and result.citations == ()


async def test_model_abstention_decision_is_kept_and_voiced() -> None:
    llm = _LLM(_answer() | {"decision": "abstain"})

    result = await _compose(llm, [_lore("lore:a", "Rover is a Resonator.")])

    assert result.text == GROUNDED_ABSTENTION and result.status == "no_evidence"


# ── Casual input keeps the model persona reply (companion lane) ─────────


@pytest.mark.parametrize("message", ("chào Chisa", "heli"))
async def test_casual_and_ambiguous_input_keep_the_model_persona_reply(message: str) -> None:
    persona_reply = "Chào Senpai~ Em ở đây nè."
    llm = _LLM({"response": persona_reply, "sentiment": {}})

    result = await GroundedComposer(llm, ContextBuilder()).compose_companion(
        message,
        emotion=EmotionState(user_id=uuid4()),
        history=[],
        memories=[],
        summary=None,
        budget=LLMCallBudget(max_calls=2),
    )

    assert result.text == persona_reply and not result.abstained


# ── Every server-owned message follows the addressing rules ─────────────


def test_failure_message_keeps_senpai_addressing() -> None:
    _assert_chisa_voice(TURN_FAILED)


@pytest.mark.parametrize(
    "name",
    (
        "GROUNDED_ABSTENTION",
        "GROUNDED_ANSWER_LEAD",
        "GROUNDED_LIST_LEAD",
        "INPUT_BLOCKED",
        "TURN_FAILED",
        "TURN_BUSY",
        "MEMORY_CONSENT_REQUIRED",
    ),
)
def test_server_owned_messages_use_chisa_voice(name: str) -> None:
    _assert_chisa_voice(getattr(chisa_voice, name))
