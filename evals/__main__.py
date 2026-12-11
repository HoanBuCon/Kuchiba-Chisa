"""CLI: ``python -m evals validate`` or ``python -m evals run --base-url URL``."""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import UTC, datetime
from pathlib import Path

import httpx

from evals.dataset import Category, GoldenCase, GoldenSet, Split, load_golden_set
from evals.entity_link import cli as entity_link_cli
from evals.memory import cli as memory_cli
from evals.report import write_report
from evals.runner import run_golden_set
from evals.targets import HttpChatTarget, HttpChatV2Target

DEFAULT_DATASET = Path("data/evaluations/golden_v2/golden_v2.yaml")
DEFAULT_OUTPUT = Path("reports/eval")
# Agentic or slow providers can take tens of seconds per turn.
HTTP_TIMEOUT_SECONDS = 120.0
EXIT_RERANKER_BILLING = 2


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m evals")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("validate", help="validate the golden set and print its composition")
    run = commands.add_parser("run", help="run the golden set against the chat HTTP API")
    run.add_argument("--base-url", required=True)
    run.add_argument("--api", choices=("v1", "v2"), default="v2")
    run.add_argument("--category", choices=[category.value for category in Category])
    run.add_argument("--split", choices=[split.value for split in Split])
    run.add_argument("--limit", type=int)
    run.add_argument(
        "--verified-only",
        action="store_true",
        help="skip cases the owner has not confirmed",
    )
    run.add_argument(
        "--baseline-only",
        action="store_true",
        help="only cases that predate golden v2.7, to stay comparable with golden v2.6 runs",
    )
    run.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    memory_cli.register(commands)
    entity_link_cli.register(commands)
    return parser


def _validate(golden: GoldenSet) -> int:
    for category in Category:
        cases = [case for case in golden.cases if case.category is category]
        holdout = sum(case.split is Split.HOLDOUT for case in cases)
        dev = len(cases) - holdout
        print(f"{category.value:16} {len(cases):4}  (dev {dev}, holdout {holdout})")
    unverified = sum(not case.verified for case in golden.cases)
    print(
        f"Golden set {golden.dataset_version}: {len(golden.cases)} cases, {unverified} unverified"
    )
    return 0


def select_cases(golden: GoldenSet, args: argparse.Namespace) -> list[GoldenCase]:
    cases = [
        case
        for case in golden.cases
        if args.category in (None, case.category.value)
        and args.split in (None, case.split.value)
        and (case.verified or not args.verified_only)
        and not (args.baseline_only and case.introduced_in)
    ]
    return cases[: args.limit] if args.limit else cases


async def _run(golden: GoldenSet, args: argparse.Namespace) -> int:
    cases = select_cases(golden, args)
    # Imported here: app settings need the runtime env, which `validate` must not require.
    from app.config.settings import settings
    from evals.reranker_preflight import RerankerBillingError, preflight_reranker

    try:
        async with httpx.AsyncClient(timeout=settings.RERANKER_TIMEOUT_SECONDS) as probe_client:
            await preflight_reranker(settings, probe_client)
    except RerankerBillingError as error:
        print(f"Eval aborted: {error}", file=sys.stderr)
        return EXIT_RERANKER_BILLING
    async with httpx.AsyncClient(base_url=args.base_url, timeout=HTTP_TIMEOUT_SECONDS) as client:
        target = HttpChatV2Target(client) if args.api == "v2" else HttpChatTarget(client)
        report = await run_golden_set(target, golden, cases)
    stem = f"{golden.dataset_version}-{target.name}-{datetime.now(UTC):%Y%m%dT%H%M%SZ}"
    json_path, markdown_path = write_report(report, args.output, stem)
    print(f"Report: {markdown_path} ({json_path.name})")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    handler = getattr(args, "handler", None)
    if handler is not None:
        return int(handler(args))
    golden = load_golden_set(args.dataset)
    if args.command == "validate":
        return _validate(golden) or memory_cli.describe() or entity_link_cli.describe()
    return asyncio.run(_run(golden, args))


if __name__ == "__main__":
    sys.exit(main())
