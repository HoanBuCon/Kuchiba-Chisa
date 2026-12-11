"""CLI for the emotion suites.

  python -m evals.emotion validate
  python -m evals.emotion labels [--max-usd 25] [--estimate-only]       (suite A, paid)
  python -m evals.emotion scenarios [--max-usd 25] [--estimate-only]    (suite B replies, paid)
  python -m evals.emotion score RUN.json [--no-judge]                   (suite B judge, paid)
  python -m evals.emotion compare BEFORE.json AFTER.json --output SHEET.md

Every paid command prints a worst-case estimate first and refuses to start above `--max-usd`.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections import Counter
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from app.config.settings import settings
from evals.emotion import (
    compare,
    cost,
    dataset,
    dryrun,
    engines,
    gateway,
    judge,
    labels,
    resume,
    scenarios,
)
from evals.emotion.cost import BudgetExceededError, BudgetTracker
from evals.emotion.gateway import Generator
from evals.emotion.resilience import EXIT_FATAL, StopSwitch

DEFAULT_OUTPUT_DIR = Path(".dev/emotion")
EXIT_OVER_BUDGET = 2
EXIT_HALTED = 3


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m evals.emotion")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("validate", help="check both datasets and print their composition")

    run_labels = commands.add_parser("labels", help="suite A: label agreement (paid)")
    run_labels.add_argument("--dataset", type=Path, default=dataset.LABELS_PATH)
    run_labels.add_argument(
        "--conditions",
        default=",".join(c.key for c in labels.DEFAULT_CONDITIONS),
        help="comma list of VARIANT@STATE, e.g. S1@t5a5",
    )
    run_labels.add_argument(
        "--repeats",
        type=int,
        default=labels.DEFAULT_REPEATS,
        help="repeats of the schema conditions (those at the default state)",
    )
    run_labels.add_argument(
        "--state-repeats",
        type=int,
        default=labels.DEFAULT_STATE_REPEATS,
        help="repeats of the conditions at a non-default state",
    )
    run_labels.add_argument("--limit", type=int)
    run_labels.add_argument(
        "--only-injection",
        action="store_true",
        help="keep only the label-injection items (to size or run the instruction-following gate)",
    )
    _paid_options(run_labels, labels.DEFAULT_CONCURRENCY)

    run_scenarios = commands.add_parser("scenarios", help="suite B: play the scenarios (paid)")
    run_scenarios.add_argument("--scenarios", type=Path, default=scenarios.SCENARIOS_PATH)
    run_scenarios.add_argument("--engine", choices=sorted(engines.ENGINES), default="current")
    run_scenarios.add_argument("--repeats", type=int, default=scenarios.DEFAULT_REPEATS)
    run_scenarios.add_argument("--only", help="comma list of scenario ids")
    _paid_options(run_scenarios, scenarios.DEFAULT_CONCURRENCY)

    score = commands.add_parser(
        "score", help="score a run; for suite B this calls the judge (paid)"
    )
    score.add_argument("run_file", type=Path)
    score.add_argument("--scenarios", type=Path, default=scenarios.SCENARIOS_PATH)
    score.add_argument("--dataset", type=Path, default=dataset.LABELS_PATH)
    score.add_argument("--judge-model", default=gateway.JUDGE_MODEL)
    score.add_argument("--no-judge", action="store_true", help="engine metrics only, no LLM call")
    score.add_argument("--sample-out", type=Path, help="where to write the 20% reading sheet")
    _paid_options(score, judge.DEFAULT_CONCURRENCY)

    both = commands.add_parser("compare", help="side-by-side table of two runs")
    both.add_argument("before", type=Path)
    both.add_argument("after", type=Path)
    both.add_argument("--output", type=Path, required=True)
    return parser


def _paid_options(parser: argparse.ArgumentParser, concurrency: int) -> None:
    parser.add_argument("--max-usd", type=float, default=cost.DEFAULT_MAX_USD)
    parser.add_argument(
        "--estimate-only",
        action="store_true",
        help="print the estimate and stop, with no LLM call",
    )
    parser.add_argument("--concurrency", type=int, default=concurrency)
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--gate-on",
        choices=("worst", "expected"),
        default="worst",
        help="which estimate must stay under --max-usd to start; the cap still stops a run",
    )
    parser.add_argument("--dry-run", action="store_true", help="fake gateway, nothing is spent")
    parser.add_argument(
        "--dry-fail-after", type=int, help="dry run only: a billing error after this many calls"
    )
    parser.add_argument(
        "--resume", type=Path, help="earlier run file whose settled results are kept"
    )
    parser.add_argument(
        "--trust-unhashed",
        help="comma list of groups (conditions, scenario ids, judge, or all) to reuse from a "
        "file written before prompt hashes existed",
    )


def _say(text: str) -> None:
    sys.stdout.write(text + "\n")


def _write_json(path: Path, document: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, ensure_ascii=False, indent=1), encoding="utf-8")


def _default_output(kind: str, dry_run: bool) -> Path:
    prefix = "dry-run-" if dry_run else ""
    return DEFAULT_OUTPUT_DIR / f"{prefix}{kind}-{datetime.now(UTC):%Y%m%dT%H%M%SZ}.json"


def _open_generator(
    args: argparse.Namespace, http: httpx.AsyncClient, model: str | None = None
) -> Generator:
    if args.dry_run:
        return dryrun.SchemaFakeGenerator(fail_after=args.dry_fail_after)
    return gateway.build_gateway(http, model)


def _preflight(
    what: str,
    calls: int,
    reused: int,
    worst_case: float,
    args: argparse.Namespace,
    details: Sequence[str],
) -> bool:
    """Prints the plan and its price before any call; False when the run must not start."""
    expected = cost.expected_usd(worst_case)
    mode = " [DRY RUN, nothing is spent]" if args.dry_run else ""
    _say(
        f"{what}: {calls} calls, worst case {worst_case:.2f} USD, "
        f"cap {args.max_usd:.2f} USD{mode}"
    )
    for line in details:
        _say(line)
    _say(f"  calls to make {calls}, reused from the earlier run {reused}")
    _say(f"  worst case {worst_case:.2f} USD (every input token a cache miss, peak price)")
    _say(
        f"  expected {expected:.2f} USD (ESTIMATE: worst case x {cost.CACHE_RATIO} "
        "measured cache ratio, not a bound)"
    )
    checked = expected if args.gate_on == "expected" else worst_case
    try:
        cost.require_within_cap(checked, args.max_usd)
    except BudgetExceededError as error:
        _say(f"Refused: {error}")
        return False
    return True


def _resume_plan(
    args: argparse.Namespace,
    kind: str,
    make_units: Callable[[dict[str, Any]], tuple[list[resume.Unit], Any]],
) -> tuple[dict[str, Any] | None, resume.ResumePlan | None, Any]:
    """Loads the earlier run and decides what may be reused; nothing when --resume is absent."""
    if args.resume is None:
        return None, None, None
    previous = resume.load_previous(args.resume, kind, dry_run=args.dry_run)
    units, extra = make_units(previous)
    return previous, resume.plan_resume(units, resume.parse_trusted(args.trust_unhashed)), extra


def _resume_meta(
    args: argparse.Namespace, previous: dict[str, Any] | None, reused: int
) -> dict[str, Any]:
    return {
        "dry_run": args.dry_run,
        "resumed_from": str(args.resume) if args.resume else None,
        "previous_spend_usd": resume.carried_spend(previous),
        "reused_results": reused,
        "trusted_unhashed": sorted(resume.parse_trusted(args.trust_unhashed)),
    }


def _finish(
    output: Path, spent: float, halted: bool, switch: StopSwitch, args: argparse.Namespace
) -> int:
    """Reports the outcome and picks the exit code: fatal provider error, cap, or clean."""
    _say(f"Run: {output} (spent {spent:.2f} USD{', dry run' if args.dry_run else ''})")
    if switch.reason is not None:
        _say(f"FATAL provider error, run halted: {switch.reason}")
        _say(f"What finished is saved; continue with the same command plus --resume {output}")
        return EXIT_FATAL
    if halted:
        _say(f"Stopped at the spend cap; continue with --resume {output}")
        return EXIT_HALTED
    return 0


def _validate(args: argparse.Namespace) -> int:
    labeled = dataset.load_labels()
    plan = dataset.composition(labeled)
    loaded = scenarios.load_scenarios()
    groups: dict[str, int] = {}
    for scenario in loaded:
        groups[scenario.group] = groups.get(scenario.group, 0) + 1
    plan["scenarios"] = {"count": len(loaded), "by_group": groups}
    plan["scenarios_match_plan"] = len(loaded) == scenarios.EXPECTED_SCENARIOS
    _say(json.dumps(plan, ensure_ascii=False, indent=1))
    return 0 if plan["matches_plan"] and plan["scenarios_match_plan"] else 1


def _labels_conditions(args: argparse.Namespace) -> list[labels.Condition]:
    return [labels.Condition.parse(key) for key in args.conditions.split(",")]


async def _labels(args: argparse.Namespace) -> int:
    labeled = dataset.load_labels(args.dataset)
    items = labeled.items[: args.limit] if args.limit else labeled.items
    if args.only_injection:
        items = tuple(item for item in items if item.injected_act)
    conditions = _labels_conditions(args)
    price = cost.price_for(settings.DEEPSEEK_MODEL)
    requested = labels.requested_keys(items, conditions, args.repeats, args.state_repeats)
    hashes = {condition.key: labels.condition_hash(condition) for condition in conditions}
    previous, plan, _ = _resume_plan(
        args, "labels", lambda run: (labels.resume_units(run, requested, hashes), None)
    )
    reuse = _reusable_records(previous, plan, labels.record_key)
    calls, worst_case = labels.estimate_usd(
        items, conditions, args.repeats, price, skip=reuse.keys(), state_repeats=args.state_repeats
    )
    to_run = Counter(key[1] for key in requested if key not in reuse)
    details = [
        f"  conditions: {', '.join(c.key for c in conditions)}; {len(items)} messages; "
        f"repeats {args.repeats} (schema conditions) / {args.state_repeats} (state conditions)",
        *(plan.lines(to_run) if plan else []),
    ]
    if not _preflight("Suite A", calls, len(reuse), worst_case, args, details):
        return EXIT_OVER_BUDGET
    if args.estimate_only:
        return 0
    budget, switch = BudgetTracker(args.max_usd), StopSwitch()
    async with httpx.AsyncClient(timeout=gateway.HTTP_TIMEOUT_SECONDS) as http:
        records, halted = await labels.run_labels(
            _open_generator(args, http),
            items,
            conditions,
            args.repeats,
            price,
            budget,
            args.concurrency,
            state_repeats=args.state_repeats,
            reuse=reuse,
            switch=switch,
        )
    meta = {
        "dataset_status": labeled.status,
        "model": settings.DEEPSEEK_MODEL,
        "temperature": labels.LABEL_TEMPERATURE,
        "repeats": args.repeats,
        "state_repeats": args.state_repeats,
        "spend_usd": budget.spent_usd,
        "halted_by_budget": halted and not switch.tripped,
        "fatal_error": switch.reason,
        "prompt_hashes": hashes,
        **_resume_meta(args, previous, len(reuse)),
    }
    metrics = labels.score_labels(items, records)
    output = args.output or _default_output("labels", args.dry_run)
    _write_json(output, {"kind": "labels", "meta": meta, "records": records, "metrics": metrics})
    return _finish(output, budget.spent_usd, halted, switch, args)


def _reusable_records(
    previous: dict[str, Any] | None,
    plan: resume.ResumePlan | None,
    key_of: Callable[[dict[str, Any]], Any],
) -> dict[Any, dict[str, Any]]:
    if previous is None or plan is None:
        return {}
    return {
        key_of(record): record
        for record in previous["records"]
        if key_of(record) in plan.reusable
    }


async def _scenarios(args: argparse.Namespace) -> int:
    loaded = scenarios.load_scenarios(args.scenarios)
    if args.only:
        wanted = set(args.only.split(","))
        loaded = [scenario for scenario in loaded if scenario.id in wanted]
    price = cost.price_for(settings.DEEPSEEK_MODEL)
    engine = engines.ENGINES[args.engine]()
    hashes = {scenario.id: scenarios.scenario_hash(scenario, engine) for scenario in loaded}
    requested = scenarios.requested_plays(loaded, args.repeats)
    previous, plan, plays = _resume_plan(
        args,
        "scenarios",
        lambda run: scenarios.resume_units(run, loaded, requested, hashes),
    )
    reuse = {key: plays[key] for key in plan.reusable} if plan else {}
    calls, worst_case = scenarios.estimate_usd(loaded, args.repeats, price, engine, reuse.keys())
    to_run = Counter(key[0] for key in requested if key not in reuse)
    details = [
        f"  engine: {engine.name}; {len(loaded)} scenarios x {args.repeats} repeats",
        *(plan.lines(to_run) if plan else []),
    ]
    if not _preflight("Suite B replies", calls, len(reuse), worst_case, args, details):
        return EXIT_OVER_BUDGET
    if args.estimate_only:
        return 0
    budget, switch = BudgetTracker(args.max_usd), StopSwitch()
    async with httpx.AsyncClient(timeout=gateway.HTTP_TIMEOUT_SECONDS) as http:
        records, halted = await scenarios.run_scenarios(
            _open_generator(args, http),
            loaded,
            args.repeats,
            engine,
            price,
            budget,
            args.concurrency,
            reuse=reuse,
            switch=switch,
        )
    meta = {
        "engine": engine.name,
        "model": settings.DEEPSEEK_MODEL,
        "temperature": scenarios.COMPOSER_TEMPERATURE,
        "repeats": args.repeats,
        "spend_usd": budget.spent_usd,
        "halted_by_budget": halted and not switch.tripped,
        "fatal_error": switch.reason,
        "prompt_hashes": hashes,
        **_resume_meta(args, previous, len(reuse)),
    }
    document = {
        "kind": "scenarios",
        "meta": meta,
        "records": records,
        "metrics": scenarios.score_states(loaded, records),
    }
    output = args.output or _default_output("scenarios", args.dry_run)
    _write_json(output, document)
    return _finish(output, budget.spent_usd, halted, switch, args)


async def _score_scenarios(args: argparse.Namespace, run: dict[str, Any]) -> int:
    loaded = scenarios.load_scenarios(args.scenarios)
    records = run["records"]
    state_scores = scenarios.score_states(loaded, records)
    if args.no_judge:
        run["metrics"] = state_scores
        _write_json(args.run_file, run)
        _say(json.dumps(state_scores, ensure_ascii=False, indent=1))
        return 0
    price = cost.price_for(args.judge_model)
    previous, plan, kept = _resume_plan(
        args,
        "scenarios",
        lambda earlier: judge.resume_units(earlier, loaded, records, args.judge_model),
    )
    reuse = {key: kept[key] for key in plan.reusable} if plan else {}
    calls, worst_case = judge.estimate_judge_usd(loaded, records, price, reuse.keys())
    to_run = judge.pending_calls(loaded, records, reuse.keys())
    details = [f"  judge: {args.judge_model}", *(plan.lines(to_run) if plan else [])]
    what = f"Judge {args.judge_model}"
    if not _preflight(what, calls, len(reuse), worst_case, args, details):
        return EXIT_OVER_BUDGET
    if args.estimate_only:
        return 0
    budget, switch = BudgetTracker(args.max_usd), StopSwitch()
    async with httpx.AsyncClient(timeout=gateway.HTTP_TIMEOUT_SECONDS) as http:
        verdicts, play_verdicts, halted = await judge.run_judge(
            _open_generator(args, http, args.judge_model),
            loaded,
            records,
            price,
            budget,
            args.concurrency,
            reuse=reuse,
            switch=switch,
        )
    run["verdicts"] = verdicts
    run["play_verdicts"] = play_verdicts
    run["judge"] = {
        "model": args.judge_model,
        "spend_usd": budget.spent_usd,
        "halted_by_budget": halted and not switch.tripped,
        "fatal_error": switch.reason,
        **_resume_meta(args, previous, len(reuse)),
    }
    run["metrics"] = judge.full_scores(records, verdicts, state_scores, play_verdicts)
    target = args.run_file.with_suffix(".dryrun.json") if args.dry_run else args.run_file
    _write_json(target, run)
    sample = judge.manual_sample(verdicts)
    sheet_path = args.sample_out or target.with_suffix(".sample.md")
    sheet_path.write_text(judge.sample_sheet(loaded, records, sample), encoding="utf-8")
    _say(json.dumps(run["metrics"], ensure_ascii=False, indent=1))
    _say(f"Reading sheet: {sheet_path} ({len(sample)} turns)")
    return _finish(target, budget.spent_usd, halted, switch, args)


def _score_labels(args: argparse.Namespace, run: dict[str, Any]) -> int:
    items = dataset.load_labels(args.dataset).items
    run["metrics"] = labels.score_labels(items, run["records"])
    _write_json(args.run_file, run)
    _say(json.dumps(run["metrics"], ensure_ascii=False, indent=1))
    return 0


async def _score(args: argparse.Namespace) -> int:
    run = json.loads(args.run_file.read_text(encoding="utf-8"))
    if run["kind"] == "labels":
        return _score_labels(args, run)
    return await _score_scenarios(args, run)


def _compare(args: argparse.Namespace) -> int:
    before = json.loads(args.before.read_text(encoding="utf-8"))
    after = json.loads(args.after.read_text(encoding="utf-8"))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(compare.compare_sheet(before, after), encoding="utf-8")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    limit = settings.LLM_DEEPSEEK_CONCURRENCY
    # Above the gateway bulkhead the extra workers are only rejected, never served faster.
    if getattr(args, "concurrency", 0) > limit:
        _say(f"Concurrency {args.concurrency} lowered to the gateway limit {limit}.")
        args.concurrency = limit
    try:
        return _dispatch(args)
    except resume.ResumeError as error:
        _say(f"Refused: {error}")
        return EXIT_OVER_BUDGET


def _dispatch(args: argparse.Namespace) -> int:
    if args.command == "validate":
        return _validate(args)
    if args.command == "compare":
        return _compare(args)
    handler = {"labels": _labels, "scenarios": _scenarios, "score": _score}[args.command]
    return asyncio.run(handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
