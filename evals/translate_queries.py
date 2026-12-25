"""Freeze English golden questions so the retrieval gate never calls an LLM (ADV-010).

Usage: python -m evals.translate_queries [--max-usd 0.50] [--estimate-only]
Only questions without a stored translation are sent; this spends LLM tokens.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections.abc import Sequence
from pathlib import Path

import httpx
import yaml

from app.config.settings import settings
from app.domain.ingestion.text_normalization import normalize_text
from app.infrastructure.knowledge.llm_query_translator import translation_prompt
from evals import paid
from evals.cost import BudgetExceededError, SpendCap, price_for
from evals.dataset import GoldenCase, Language, load_golden_set
from evals.gateway import build_gateway
from evals.retrieval import GOLDEN_PATH, TRANSLATIONS_PATH, in_gate, load_translations

HTTP_TIMEOUT_SECONDS = 30


def needs_translation(case: GoldenCase, stored: dict[str, str]) -> bool:
    return in_gate(case) and case.language != Language.EN and case.id not in stored


def _save(path: Path, translations: dict[str, str]) -> None:
    text = yaml.safe_dump(dict(sorted(translations.items())), allow_unicode=True, width=1000)
    path.write_text(text, encoding="utf-8")


async def _main(args: argparse.Namespace) -> int:
    stored = load_translations(TRANSLATIONS_PATH)
    pending = [
        (case.id, translation_prompt(normalize_text(case.turns[-1].message)))
        for case in load_golden_set(GOLDEN_PATH).cases
        if needs_translation(case, stored)
    ]
    price = price_for(settings.DEEPSEEK_MODEL)
    worst_case = sum(paid.call_ceiling_usd(prompt, price) for _, prompt in pending)
    if not paid.within_cap(len(pending), worst_case, args.max_usd):
        return paid.EXIT_OVER_CAP
    if args.estimate_only:
        return 0
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT_SECONDS) as http:
        gateway = paid.CappedGenerator(build_gateway(http), price, SpendCap(args.max_usd))
        for case_id, prompt in pending:
            try:
                response = await gateway.generate(prompt)
            except BudgetExceededError as error:
                # What was translated is already saved, so a new run resumes from here.
                sys.stderr.write(f"Stopped: {error}\n")
                return paid.EXIT_OVER_CAP
            stored[case_id] = response.parsed["query"]
            _save(TRANSLATIONS_PATH, stored)
    sys.stdout.write(f"translated {len(pending)}, stored {len(stored)}\n")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="evals.translate_queries")
    paid.add_cap_arguments(parser)
    return asyncio.run(_main(parser.parse_args(argv)))


if __name__ == "__main__":
    raise SystemExit(main())
