"""`python -m evals agentic`: the R4 exit gate over the v2 HTTP API (QUAL-007, COST-002)."""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Sequence
from contextlib import AsyncExitStack
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

import httpx
from sqlalchemy.exc import SQLAlchemyError

from evals.agentic.cost import (
    DEFAULT_MAX_USD,
    RunEstimate,
    SpendCap,
    estimate_run,
    require_within_cap,
)
from evals.agentic.dryrun import DryRunGateway, DryRunTarget
from evals.agentic.report import write_agentic_report
from evals.agentic.runner import AgenticReport, JudgeResults, load_baseline, run_agentic
from evals.agentic.usage import MeteredTarget, PostgresUsageSource
from evals.dataset import Category, GoldenCase, GoldenSet, Split
from evals.emotion.cost import BudgetExceededError
from evals.scoring import CaseResult
from evals.targets import EvalTarget, HttpChatV2Target

if TYPE_CHECKING:
    from evals.emotion.gateway import Generator

DEFAULT_OUTPUT = Path("reports/eval/agentic")
DEFAULT_TOKEN_ENV = "EVAL_AGENTIC_TOKEN"
HTTP_TIMEOUT_SECONDS = 120.0
MODE_AGENTIC = "agentic"
MODE_ADVANCED = "advanced"
MODE_COMPARE = "compare"
EXIT_USAGE = 2
EXIT_OVER_CAP = 3
EXIT_NO_COST_SOURCE = 4
EXIT_RERANKER_BILLING = 5
EXIT_GATE_FAILED = 6
COST_SOURCE_DB = "db"
COST_SOURCE_NONE = "none"


def add_parser(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    run = commands.add_parser("agentic", help="measure the Agentic exit gate (QUAL-007, COST-002)")
    run.add_argument(
        "--base-url", help="dev stack URL; not needed for --dry-run or --estimate-only"
    )
    run.add_argument(
        "--token-env",
        default=DEFAULT_TOKEN_ENV,
        help="environment variable holding a chat bearer token of an account that may use Agentic",
    )
    run.add_argument(
        "--mode",
        choices=(MODE_AGENTIC, MODE_COMPARE),
        default=MODE_COMPARE,
        help="compare also runs the Advanced baseline QUAL-007 needs",
    )
    run.add_argument("--baseline-report", type=Path, help="reuse the baseline of an earlier report")
    run.add_argument("--category", choices=[category.value for category in Category])
    run.add_argument("--split", choices=[split.value for split in Split])
    run.add_argument("--limit", type=int)
    run.add_argument("--verified-only", action="store_true")
    run.add_argument("--max-usd", type=float, default=DEFAULT_MAX_USD)
    run.add_argument("--estimate-only", action="store_true", help="print the worst case and stop")
    run.add_argument("--dry-run", action="store_true", help="fake targets: no network, no spend")
    run.add_argument("--judge", action="store_true", help="also judge groundedness (QUAL-001/002)")
    run.add_argument(
        "--cost-source",
        choices=(COST_SOURCE_DB, COST_SOURCE_NONE),
        default=COST_SOURCE_DB,
        help="db reads thread_turns of the dev stack; none leaves the cost unmeasured",
    )
    run.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)


def _say(message: str) -> None:
    sys.stdout.write(f"{message}\n")


def _fail(message: str) -> None:
    sys.stderr.write(f"{message}\n")


def _print_estimate(estimate: RunEstimate, max_usd: float, case_count: int) -> None:
    _say(
        f"{case_count} cases, {estimate.turns} turns: worst case {estimate.worst_case_usd:.4f} USD "
        f"(agentic {estimate.agentic_usd:.4f}, baseline {estimate.baseline_usd:.4f}, "
        f"judge {estimate.judge_usd:.4f}), cap {max_usd:.2f} USD"
    )


def _judge_with(cases: Sequence[GoldenCase], gateway: Generator) -> JudgeResults:
    from evals.agentic.judging import judge_results

    questions = {case.id: case.turns[-1].message for case in cases}

    async def judge(results: Sequence[CaseResult], cap: SpendCap):
        return await judge_results(results, questions, gateway, cap)

    return judge


def _print_verdicts(report: AgenticReport) -> None:
    for gate in report.gates:
        if gate.requirement:
            verdict = {None: "n/a", True: "pass", False: "FAIL"}[gate.passed]
            bound = "<=" if gate.ceiling else ">="
            _say(
                f"{gate.requirement}: {gate.metric} {gate.value} "
                f"(need {bound} {gate.floor:g}, n={gate.n_scored}/{gate.n_expected}): {verdict}"
            )


def _finish(report: AgenticReport, args: argparse.Namespace) -> int:
    stamp = f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}"
    stem = f"{report.dataset_version}-{report.agentic.target}-{stamp}"
    json_path, markdown_path = write_agentic_report(report, args.output, stem)
    _print_verdicts(report)
    _say(f"Spent {report.spent_usd:.5f} of {report.max_usd:.2f} USD")
    _say(f"Report: {markdown_path} ({json_path.name})")
    blocked = any(gate.blocking and gate.passed is False for gate in report.gates)
    return EXIT_GATE_FAILED if blocked else 0


async def _run_dry(
    golden: GoldenSet,
    cases: Sequence[GoldenCase],
    args: argparse.Namespace,
    baseline: Sequence[CaseResult] | None,
    compare: bool,
) -> int:
    judge = _judge_with(cases, DryRunGateway()) if args.judge else None
    report = await run_agentic(
        golden=golden,
        cases=cases,
        agentic_target=DryRunTarget(MODE_AGENTIC),
        advanced_target=DryRunTarget(MODE_ADVANCED) if compare else None,
        baseline_results=baseline,
        cap=SpendCap(args.max_usd),
        judge=judge,
        dry_run=True,
    )
    return _finish(report, args)


async def _run_live(
    golden: GoldenSet,
    cases: Sequence[GoldenCase],
    args: argparse.Namespace,
    baseline: Sequence[CaseResult] | None,
    compare: bool,
) -> int:
    # Imported here: app settings need the runtime env, which estimating must not require.
    from app.config.settings import settings
    from evals.reranker_preflight import RerankerBillingError, preflight_reranker

    token = os.environ.get(args.token_env)
    if not args.base_url or not token:
        _fail(f"--base-url and the {args.token_env} environment variable are required")
        return EXIT_USAGE
    async with AsyncExitStack() as stack:
        probe = await stack.enter_async_context(
            httpx.AsyncClient(timeout=settings.RERANKER_TIMEOUT_SECONDS)
        )
        try:
            await preflight_reranker(settings, probe)
        except RerankerBillingError as error:
            _fail(f"Eval aborted: {error}")
            return EXIT_RERANKER_BILLING
        client = await stack.enter_async_context(
            httpx.AsyncClient(base_url=args.base_url, timeout=HTTP_TIMEOUT_SECONDS)
        )
        agentic: EvalTarget = HttpChatV2Target(
            client, bearer_token=token, mode_override=MODE_AGENTIC
        )
        advanced: EvalTarget | None = (
            HttpChatV2Target(client, bearer_token=token, mode_override=MODE_ADVANCED)
            if compare
            else None
        )
        if args.cost_source == COST_SOURCE_DB:
            source = PostgresUsageSource.connect(settings.DATABASE_URL)
            stack.push_async_callback(source.close)
            try:
                await source.ping()
            except (SQLAlchemyError, OSError) as error:
                _fail(f"Cost source unreachable ({type(error).__name__}); use --cost-source none")
                return EXIT_NO_COST_SOURCE
            agentic = MeteredTarget(agentic, source)
            advanced = MeteredTarget(advanced, source) if advanced else None
        judge = None
        if args.judge:
            from evals.emotion.gateway import JUDGE_MODEL, build_gateway

            llm_http = await stack.enter_async_context(
                httpx.AsyncClient(timeout=HTTP_TIMEOUT_SECONDS)
            )
            judge = _judge_with(cases, build_gateway(llm_http, JUDGE_MODEL))
        report = await run_agentic(
            golden=golden,
            cases=cases,
            agentic_target=agentic,
            advanced_target=advanced,
            baseline_results=baseline,
            cap=SpendCap(args.max_usd),
            judge=judge,
            dry_run=False,
        )
    return _finish(report, args)


async def run_command(
    golden: GoldenSet, cases: Sequence[GoldenCase], args: argparse.Namespace
) -> int:
    if not cases:
        _fail("No case matches the filters")
        return EXIT_USAGE
    baseline = None
    if args.baseline_report:
        try:
            baseline = load_baseline(args.baseline_report, golden, dry_run=args.dry_run)
        except (OSError, ValueError, KeyError) as error:
            _fail(f"Unusable baseline report: {error}")
            return EXIT_USAGE
    compare = args.mode == MODE_COMPARE and baseline is None
    estimate = estimate_run(cases, baseline=compare, judge=args.judge)
    _print_estimate(estimate, args.max_usd, len(cases))
    if args.estimate_only:
        return 0
    try:
        require_within_cap(estimate, args.max_usd)
    except BudgetExceededError as error:
        _fail(f"Refusing to start: {error}")
        return EXIT_OVER_CAP
    if args.dry_run:
        return await _run_dry(golden, cases, args, baseline, compare)
    return await _run_live(golden, cases, args, baseline, compare)
