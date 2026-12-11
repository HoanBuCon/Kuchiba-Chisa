"""Grounding judge over the Agentic answers, reusing the golden judge's prompt and scoring."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import asdict

from app.domain.interfaces.llm_provider import LLMError
from evals.agentic.cost import JUDGE_CASE_USD, SpendCap
from evals.agentic.metrics import Grounding
from evals.emotion.cost import price_for, usage_cost_usd
from evals.emotion.gateway import JUDGE_MODEL, Generator
from evals.judge import Verdict, judge_prompt, judgeable, parse_verdict, summarize
from evals.scoring import CaseResult


async def _judge_one(
    result: CaseResult, question: str, gateway: Generator, cap: SpendCap, model: str
) -> Verdict | None:
    case = asdict(result)
    try:
        prompt = judge_prompt(question, case)
        response = await gateway.generate(prompt)
    except LLMError:
        cap.charge(None, JUDGE_CASE_USD)
        return None
    except (KeyError, TypeError):
        return None
    cap.charge(usage_cost_usd(price_for(model), response), JUDGE_CASE_USD)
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
    verdicts: list[Verdict] = []
    failed: list[str] = []
    for result in results:
        if not judgeable(asdict(result)):
            continue
        if not cap.allows(JUDGE_CASE_USD):
            break
        verdict = await _judge_one(result, questions[result.case_id], gateway, cap, model)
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
    )
