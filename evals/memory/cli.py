"""`python -m evals memory`: plan, price, then play the scenarios against the v2 chat API."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from evals.dataset import Split
from evals.memory.dataset import DEFAULT_PATH, MemoryCategory, MemorySet, Scenario, load_memory_set

DEFAULT_OUTPUT = Path("reports/eval")
DEFAULT_MAX_USD = 2.0


def register(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    memory = commands.add_parser("memory", help="multi-session memory scenarios (QUAL-008)")
    memory.add_argument("--scenarios", type=Path, default=DEFAULT_PATH)
    memory.add_argument("--base-url", help="a local development server; required unless dry run")
    memory.add_argument("--category", choices=[c.value for c in MemoryCategory])
    memory.add_argument("--split", choices=[s.value for s in Split])
    memory.add_argument("--limit", type=int)
    memory.add_argument("--verified-only", action="store_true")
    memory.add_argument("--no-judge", action="store_true", help="deterministic checks only")
    memory.add_argument("--max-usd", type=float, default=DEFAULT_MAX_USD)
    memory.add_argument("--estimate-only", action="store_true", help="print the plan and stop")
    memory.add_argument("--dry-run", action="store_true", help="offline backend and fake judge")
    memory.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    memory.set_defaults(handler=handle)


def select_scenarios(dataset: MemorySet, args: argparse.Namespace) -> list[Scenario]:
    chosen = [
        scenario
        for scenario in dataset.scenarios
        if args.category in (None, scenario.category.value)
        and args.split in (None, scenario.split.value)
        and (scenario.verified or not args.verified_only)
    ]
    return chosen[: args.limit] if args.limit else chosen


def handle(args: argparse.Namespace) -> int:
    # Imported here: planning reads app settings, which `validate` must not require.
    from evals.memory.execute import execute

    return execute(args)


def describe(path: Path = DEFAULT_PATH) -> int:
    """The line `validate` prints for this suite."""
    dataset = load_memory_set(path)
    for category in MemoryCategory:
        group = [s for s in dataset.scenarios if s.category is category]
        probes = sum(len(s.probe_ids) for s in group)
        sys.stdout.write(
            f"memory/{category.value:12} {len(group):3} scenarios, {probes:3} scored\n"
        )
    unverified = sum(not s.verified for s in dataset.scenarios)
    sys.stdout.write(
        f"Memory set {dataset.dataset_version}: {len(dataset.scenarios)} scenarios, "
        f"{unverified} unverified\n"
    )
    return 0
