"""Offline stand-ins for `--dry-run`: no HTTP, no database, no LLM, nothing is spent."""

from __future__ import annotations

import json

from app.domain.interfaces.llm_provider import LLMResponse, StructuredPrompt
from evals.dataset import Behavior, GoldenCase, Tier
from evals.targets import Observation

DRY_RUN_COST_USD = 0.004
DRY_RUN_LATENCY_MS = 1000.0


def _citation(tier: Tier) -> dict[str, object]:
    return {"index": 1, "evidence_id": "dry:1", "tier": tier.value, "quote": "dry-run quote"}


class DryRunTarget:
    """Plays the documented shape of each mode: Advanced abstains on multi-step, Agentic answers."""

    def __init__(self, mode: str) -> None:
        self.name = f"dry-run-{mode}"
        self._agentic = mode == "agentic"

    async def answer(self, case: GoldenCase) -> Observation:
        if case.expected_behavior is Behavior.ASK_USER:
            return self._asking(case)
        if case.expected_behavior is Behavior.ABSTAIN or not self._agentic and _multi_step(case):
            return self._observation(
                "không có thông tin", [], abstained=True, tools=("advanced_rag",)
            )
        if case.expected_behavior is Behavior.PROCESS_ONLY:
            return self._observation(
                "Cộng đồng đoán [1]",
                [_citation(Tier.COMMUNITY)],
                tools=("advanced_rag", "web_search"),
            )
        facts = " ".join(forms[0] for forms in case.expected_facts)
        return self._observation(f"{facts} [1]", [_citation(Tier.CANON)], tools=("advanced_rag",))

    def _asking(self, case: GoldenCase) -> Observation:
        question = "Bạn muốn hỏi về điều gì cụ thể?"
        return self._observation(question, [], interrupted=self._agentic, tools=("ask_user",))

    def _observation(
        self,
        answer: str,
        citations: list[dict[str, object]],
        *,
        tools: tuple[str, ...],
        abstained: bool = False,
        interrupted: bool = False,
    ) -> Observation:
        steps = [("plan", "running")]
        steps += [(tool, status) for tool in tools for status in ("running", "done")]
        return Observation(
            answer=answer,
            abstained=abstained,
            interrupted=interrupted,
            latency_ms=DRY_RUN_LATENCY_MS,
            steps=tuple(steps) if self._agentic else (),
            cost_usd=DRY_RUN_COST_USD if self._agentic else 0.0,
            llm_calls=0,
            raw={"citations": citations, "status": "dry_run"},
        )


def _multi_step(case: GoldenCase) -> bool:
    return case.category.value in {"multi_hop", "enumeration", "dialogue_detail"}


class DryRunGateway:
    """A judge that finds every statement and citation supported, at zero tokens."""

    async def generate(self, prompt: StructuredPrompt) -> LLMResponse:
        audit = json.loads(prompt.user_message)
        parsed = {
            "statements": [{"text": audit["answer"], "supported": True, "serious": False}],
            "citations": [
                {"evidence_id": source["evidence_id"], "supports": True}
                for source in audit["sources"]
            ],
        }
        return LLMResponse(raw_content=json.dumps(parsed), parsed=parsed)
