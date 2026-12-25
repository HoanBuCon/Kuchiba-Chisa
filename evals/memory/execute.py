"""Plans, prices and plays a memory run; imported lazily because it needs the runtime env."""

from __future__ import annotations

import argparse
import asyncio
import secrets
import sys
from collections.abc import Sequence
from datetime import UTC, datetime

import httpx

from evals.emotion import cost, dryrun, gateway
from evals.emotion.cost import BudgetExceededError, BudgetTracker
from evals.gates import exit_code_for
from evals.memory import plan as planning
from evals.memory.backend import DryRunBackend, HttpMemoryBackend, MemoryBackend
from evals.memory.cli import select_scenarios
from evals.memory.credentials import SigningRefusedError, WorkloadSigner
from evals.memory.dataset import MemorySet, Scenario, load_memory_set
from evals.memory.jobs import SqlJobProbe
from evals.memory.judge import LlmProbeJudge, ProbeJudge
from evals.memory.report import write_report
from evals.memory.runner import TurnSpend
from evals.memory.suite import run_suite

HTTP_TIMEOUT_SECONDS = 180.0
EXIT_OVER_BUDGET = 2
EXIT_SIGNING_REFUSED = 5
RUN_ID_BYTES = 4


def _say(text: str) -> None:
    sys.stdout.write(text + "\n")


def preflight(plan: planning.Plan, max_usd: float, *, dry_run: bool) -> bool:
    mode = " [DRY RUN, nothing is spent]" if dry_run else ""
    _say(
        f"memory: {plan.scenarios} scenarios, {plan.turns} chat turns, {plan.judge_calls} judge "
        f"calls, cap {max_usd:.2f} USD{mode}"
    )
    _say(f"  worst case {plan.worst_case_usd:.2f} USD (assumed token counts, not measured)")
    _say(f"  expected {plan.expected_usd:.2f} USD (ESTIMATE: worst case x {cost.CACHE_RATIO})")
    try:
        cost.require_within_cap(plan.worst_case_usd, max_usd)
    except BudgetExceededError as error:
        _say(f"Refused: {error}")
        return False
    return True


def _open_judge(
    args: argparse.Namespace, http: httpx.AsyncClient, tracker: BudgetTracker
) -> ProbeJudge | None:
    if args.no_judge:
        return None
    generator = dryrun.SchemaFakeGenerator() if args.dry_run else gateway.build_gateway(http, None)
    return LlmProbeJudge(generator, tracker, planning.turn_price())


async def _play(
    args: argparse.Namespace,
    dataset: MemorySet,
    scenarios: Sequence[Scenario],
    signer: WorkloadSigner | None,
) -> int:
    plan = planning.build_plan(scenarios, judged=not args.no_judge)
    tracker = BudgetTracker(args.max_usd)
    spend = TurnSpend(tracker, plan.per_turn_usd)
    run_id = secrets.token_hex(RUN_ID_BYTES)
    probe = None if signer is None else SqlJobProbe()
    # The signed traffic ignores proxy variables; the judge's provider calls may need them.
    async with (
        httpx.AsyncClient(timeout=HTTP_TIMEOUT_SECONDS) as judge_http,
        httpx.AsyncClient(
            base_url=signer.target if signer else "http://dry-run.invalid",
            timeout=HTTP_TIMEOUT_SECONDS,
            trust_env=False,
        ) as chat_http,
    ):
        backend: MemoryBackend = (
            DryRunBackend()
            if signer is None or probe is None
            else HttpMemoryBackend.over(chat_http, signer, probe)
        )
        target = "dry-run" if probe is None else "chisa-v2-http-discord-workload"
        try:
            report = await run_suite(
                backend,
                dataset,
                scenarios,
                _open_judge(args, judge_http, tracker),
                spend,
                run_id=run_id,
                target=target,
                dry_run=args.dry_run,
            )
        finally:
            if probe is not None:
                await probe.close()
    stem = f"{dataset.dataset_version}-{target}-{datetime.now(UTC):%Y%m%dT%H%M%SZ}"
    json_path, markdown_path = write_report(report, args.output, stem)
    _say(f"Report: {markdown_path} ({json_path.name})")
    return EXIT_OVER_BUDGET if report.halted else exit_code_for(report.gates)


def execute(args: argparse.Namespace) -> int:
    dataset = load_memory_set(args.scenarios)
    scenarios = select_scenarios(dataset, args)
    if not scenarios:
        _say("No scenario matches the filters.")
        return 1
    plan = planning.build_plan(scenarios, judged=not args.no_judge)
    if not preflight(plan, args.max_usd, dry_run=args.dry_run) or args.estimate_only:
        return EXIT_OVER_BUDGET if plan.worst_case_usd > args.max_usd else 0
    try:
        signer = None if args.dry_run else WorkloadSigner.from_environment(args.base_url or "")
    except SigningRefusedError as error:
        _say(f"Refused: {error}.")
        return EXIT_SIGNING_REFUSED
    return asyncio.run(_play(args, dataset, scenarios, signer))
