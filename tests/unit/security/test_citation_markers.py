"""Server-numbered inline citations in the evidence-lane output (GRD-001, citations v2)."""

from __future__ import annotations

import re

import pytest

from app.domain.models.evidence import (
    Evidence,
    EvidenceAccess,
    EvidenceProvenance,
    EvidenceScore,
)
from app.domain.services.guardrails import BilingualOutputAssembler
from app.domain.services.guardrails.citation_markers import (
    number_by_first_citation,
    with_marker,
)

TEXT_A = "Jinhsi is the Magistrate of Jinzhou and has served for 3 years."
TEXT_B = "Jinzhou is a city in Huanglong."
CLAIM_A = ("Jinhsi is the Magistrate of Jinzhou.", "Jinhsi là Magistrate của Jinzhou.")
CLAIM_B = ("Jinzhou is a city in Huanglong.", "Jinzhou là một thành phố ở Huanglong.")
LEAD = "Em tra được thế này nè Senpai: "
FRAME = "Em tìm được trong tư liệu gốc nè Senpai: “{quote}”"
MARKER = re.compile(r"\[(\d+)\]")


def _evidence(evidence_id: str, text: str) -> Evidence:
    return Evidence(
        evidence_id=evidence_id,
        kind="lore",
        text=text,
        provenance=EvidenceProvenance(
            source_id=evidence_id, source_type="wiki", collection="lore_canon"
        ),
        access=EvidenceAccess(scope="public"),
        score=EvidenceScore(final=0.9),
    )


EVIDENCE = [_evidence("lore:a", TEXT_A), _evidence("lore:b", TEXT_B)]
QUOTES = {"lore:a": TEXT_A, "lore:b": TEXT_B}


def _claim(evidence_id: str, texts: tuple[str, str] = CLAIM_A) -> dict:
    return {
        "evidence_id": evidence_id,
        "quote": QUOTES[evidence_id],
        "claim_en": texts[0],
        "claim_vi": texts[1],
    }


def _payload(*claims: dict) -> dict:
    return {
        "decision": "answer",
        "lead": "",
        "claims": list(claims),
        "closing": "",
        "sentiment": {},
    }


def _assemble(*claims: dict, numbered: bool = True):
    return BilingualOutputAssembler(numbered=numbered).assemble(
        payload=_payload(*claims),
        evidence=EVIDENCE,
        question="Jinhsi là ai?",
        abstention_answer="Chưa đủ.",
        extractive_frame=FRAME,
        fallback_lead=LEAD,
    )


def test_marker_goes_before_the_final_punctuation() -> None:
    assert with_marker("Chisa là học sinh.", 1) == "Chisa là học sinh [1]."
    assert with_marker("Thật sao?!", 2) == "Thật sao [2]?!"
    assert with_marker("Không có dấu", 3) == "Không có dấu [3]"


def test_numbers_follow_first_citation_and_reuse_the_source() -> None:
    assert number_by_first_citation(["b", "a", "b", "c"]) == {"b": 1, "a": 2, "c": 3}


def test_each_claim_gets_its_source_number_in_order_of_first_citation() -> None:
    result = _assemble(_claim("lore:b", CLAIM_B), _claim("lore:a"), _claim("lore:b", CLAIM_B))

    assert result.answer == (
        f"{LEAD.strip()} Jinzhou là một thành phố ở Huanglong [1]."
        " Jinhsi là Magistrate của Jinzhou [2]."
        " Jinzhou là một thành phố ở Huanglong [1]."
    )
    assert result.citations == ["lore:b", "lore:a"]


def test_flag_off_text_is_unchanged() -> None:
    result = _assemble(_claim("lore:a"), numbered=False)

    assert MARKER.search(result.answer) is None
    assert result.answer.endswith("Jinhsi là Magistrate của Jinzhou.")


def test_extractive_quotes_are_numbered_too() -> None:
    wrong = ("Jinhsi commands the Black Shores army.", "Jinhsi chỉ huy quân đội.")
    result = _assemble(_claim("lore:a", wrong), _claim("lore:b", wrong))

    assert result.answer == (
        "Jinhsi is the Magistrate of Jinzhou and has served for 3 years [1]."
        " Jinzhou is a city in Huanglong [2]."
    )
    assert result.presented_answer == FRAME.format(quote=result.answer)
    assert result.citations == ["lore:a", "lore:b"]


@pytest.mark.parametrize(
    "order",
    [("lore:a",), ("lore:b", "lore:a"), ("lore:a", "lore:b", "lore:a", "lore:b")],
)
def test_every_marker_exists_in_citations_and_numbers_are_contiguous(order) -> None:
    claims = [_claim(i, CLAIM_A if i == "lore:a" else CLAIM_B) for i in order]

    result = _assemble(*claims)

    numbers = sorted({int(n) for n in MARKER.findall(result.answer)})
    assert numbers == list(range(1, len(result.citations) + 1))
