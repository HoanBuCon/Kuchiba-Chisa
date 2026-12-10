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
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from app.config.settings import settings
from evals.emotion import compare, cost, dataset, gateway, judge, labels, scenarios
from evals.emotion.cost import BudgetExceededError, BudgetTracker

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
    run_labels.add_argument("--repeats", type=int, default=labels.DEFAULT_REPEATS)
    run_labels.add_argument("--limit", type=int)
    _paid_options(run_labels, labels.DEFAULT_CONCURRENCY)

    run_scenarios = commands.add_parser("scenarios", help="suite B: play the scenarios (paid)")
    run_scenarios.add_argument("--scenarios", type=Path, default=scenarios.SCENARIOS_PATH)
    run_scenarios.add_argument("--engine", choices=sorted(scenarios.ENGINES), default="current")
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
        "--dry-run",
        action="store_true",
        help="print the estimate and stop, with no LLM call",
    )
    parser.add_argument("--concurrency", type=int, default=concurrency)
    parser.add_argument("--output", type=Path)


def _say(text: str) -> None:
    sys.stdout.write(text + "\n")


def _write_json(path: Path, document: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, ensure_ascii=False, indent=1), encoding="utf-8")


def _default_output(kind: str) -> Path:
    return DEFAULT_OUTPUT_DIR / f"{kind}-{datetime.now(UTC):%Y%m%dT%H%M%SZ}.json"


def _gate(calls: int, estimate_usd: float, max_usd: float, what: str) -> bool:
    """Prints the estimate; False when the run must not start."""
    _say(f"{what}: {calls} calls, worst case {estimate_usd:.2f} USD, cap {max_usd:.2f} USD")
    try:
        cost.require_within_cap(estimate_usd, max_usd)
    except BudgetExceededError as error:
        _say(f"Refused: {error}")
        return False
    return True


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


async def _labels(args: argparse.Namespace) -> int:
    labeled = dataset.load_labels(args.dataset)
    items = labeled.items[: args.limit] if args.limit else labeled.items
    conditions = [labels.Condition.parse(key) for key in args.conditions.split(",")]
    price = cost.price_for(settings.DEEPSEEK_MODEL)
    calls, estimate = labels.estimate_usd(items, conditions, args.repeats, price)
    if not _gate(calls, estimate, args.max_usd, "Suite A") or args.estimate_only:
        return EXIT_OVER_BUDGET if not args.estimate_only else 0
    budget = BudgetTracker(args.max_usd)
    async with httpx.AsyncClient(timeout=gateway.HTTP_TIMEOUT_SECONDS) as http:
        records, halted = await labels.run_labels(
            gateway.build_gateway(http),
            items,
            conditions,
            args.repeats,
            price,
            budget,
            args.concurrency,
        )
    metrics = labels.score_labels(items, records)
    meta = {
        "dataset_status": labeled.status,
        "model": settings.DEEPSEEK_MODEL,
        "repeats": args.repeats,
        "spend_usd": budget.spent_usd,
        "halted_by_budget": halted,
    }
    output = args.output or _default_output("labels")
    _write_json(output, {"kind": "labels", "meta": meta, "records": records, "metrics": metrics})
    _say(f"Run: {output} (spent {budget.spent_usd:.2f} USD)")
    return EXIT_HALTED if halted else 0


async def _scenarios(args: argparse.Namespace) -> int:
    loaded = scenarios.load_scenarios(args.scenarios)
    if args.only:
        wanted = set(args.only.split(","))
        loaded = [scenario for scenario in loaded if scenario.id in wanted]
    price = cost.price_for(settings.DEEPSEEK_MODEL)
    calls, estimate = scenarios.estimate_usd(loaded, args.repeats, price)
    if not _gate(calls, estimate, args.max_usd, "Suite B replies") or args.estimate_only:
        return EXIT_OVER_BUDGET if not args.estimate_only else 0
    budget = BudgetTracker(args.max_usd)
    engine = scenarios.ENGINES[args.engine]()
    async with httpx.AsyncClient(timeout=gateway.HTTP_TIMEOUT_SECONDS) as http:
        records, halted = await scenarios.run_scenarios(
            gateway.build_gateway(http),
            loaded,
            args.repeats,
            engine,
            price,
            budget,
            args.concurrency,
        )
    meta = {
        "engine": engine.name,
        "model": settings.DEEPSEEK_MODEL,
        "repeats": args.repeats,
        "spend_usd": budget.spent_usd,
        "halted_by_budget": halted,
    }
    document = {
        "kind": "scenarios",
        "meta": meta,
        "records": records,
        "metrics": scenarios.score_states(loaded, records),
    }
    output = args.output or _default_output("scenarios")
    _write_json(output, document)
    _say(f"Run: {output} (spent {budget.spent_usd:.2f} USD)")
    return EXIT_HALTED if halted else 0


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
    calls, estimate = judge.estimate_judge_usd(records, price)
    if not _gate(calls, estimate, args.max_usd, f"Judge {args.judge_model}") or args.estimate_only:
        return EXIT_OVER_BUDGET if not args.estimate_only else 0
    budget = BudgetTracker(args.max_usd)
    async with httpx.AsyncClient(timeout=gateway.HTTP_TIMEOUT_SECONDS) as http:
        verdicts, halted = await judge.run_judge(
            gateway.build_gateway(http, args.judge_model),
            loaded,
            records,
            price,
            budget,
            args.concurrency,
        )
    run["verdicts"] = verdicts
    run["judge"] = {
        "model": args.judge_model,
        "spend_usd": budget.spent_usd,
        "halted_by_budget": halted,
    }
    run["metrics"] = judge.full_scores(records, verdicts, state_scores)
    _write_json(args.run_file, run)
    sample = judge.manual_sample(verdicts)
    sheet_path = args.sample_out or args.run_file.with_suffix(".sample.md")
    sheet_path.write_text(judge.sample_sheet(loaded, records, sample), encoding="utf-8")
    _say(json.dumps(run["metrics"], ensure_ascii=False, indent=1))
    _say(
        f"Reading sheet: {sheet_path} ({len(sample)} turns); judge spent {budget.spent_usd:.2f} USD"
    )
    return EXIT_HALTED if halted else 0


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
    if args.command == "validate":
        return _validate(args)
    if args.command == "compare":
        return _compare(args)
    handler = {"labels": _labels, "scenarios": _scenarios, "score": _score}[args.command]
    return asyncio.run(handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
