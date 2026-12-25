"""Grounding judge over the Agentic answers, reusing the golden judge's prompt and scoring."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import asdict

from app.domain.interfaces.llm_provider import LLMError, StructuredPrompt
from evals.agentic.cost import JUDGE_CASE_USD, SpendCap
from evals.agentic.metrics import Grounding
from evals.emotion.cost import price_for, prompt_tokens, usage_cost_usd, worst_case_usd
from evals.emotion.gateway import JUDGE_MODEL, Generator
from evals.judge import MAX_TOKENS, Verdict, judge_prompt, judgeable, parse_verdict, summarize
from evals.scoring import CaseResult


def _reserve_usd(prompt: StructuredPrompt, model: str) -> float:
    """Long quotes can pass the flat per-case estimate, so size the call from its own prompt."""
    sized = worst_case_usd(price_for(model), 1, prompt_tokens(prompt), MAX_TOKENS)
    return max(JUDGE_CASE_USD, sized)


async def _judge_one(
    case: Mapping[str, object],
    prompt: StructuredPrompt,
    gateway: Generator,
    cap: SpendCap,
    model: str,
) -> Verdict | None:
    reserve = _reserve_usd(prompt, model)
    try:
        response = await gateway.generate(prompt)
    except LLMError:
        cap.charge(None, reserve)
        return None
    # A reply without usage figures is unpriced, never free.
    cost = usage_cost_usd(price_for(model), response) if response.input_tokens else None
    cap.charge(cost, reserve)
    try:
        return parse_verdict(case, response.parsed)
    except (KeyError, TypeError):
        return None


async def judge_results(
    results: Sequence[CaseResult],
    questions: Mapping[str, str],
    gateway: Generator,
    cap: SpendCap,
    model: str = JUDGE_MODEL,
) -> Grounding:
    """Judges every answer that cites the corpus; stops quietly once the spend cap is reached."""
    pending = [result for result in results if judgeable(asdict(result))]
    verdicts: list[Verdict] = []
    failed: list[str] = []
    for result in pending:
        case = asdict(result)
        try:
            prompt = judge_prompt(questions[result.case_id], case)
        except (KeyError, TypeError):
            failed.append(result.case_id)
            continue
        if not cap.allows(_reserve_usd(prompt, model)):
            break
        verdict = await _judge_one(case, prompt, gateway, cap, model)
        if verdict is None:
            # A failed judgement stays visible instead of silently shrinking the sample.
            failed.append(result.case_id)
        else:
            verdicts.append(verdict)
    summary = summarize(verdicts, 0, failed)
    return Grounding(
        judged_cases=summary.judged_cases,
        groundedness=summary.groundedness,
        citation_precision=summary.citation_precision,
        serious_statements=summary.serious_statements,
        judgeable_cases=len(pending),
    )
