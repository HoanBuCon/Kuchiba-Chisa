"""`python -m evals entity-link`: build the E9 query set, then measure the Han-Viet flag A/B."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from evals.dataset import Split
from evals.entity_link.build import DEFAULT_SIZE
from evals.entity_link.dataset import DEFAULT_PATH, EntityQuery, QueryKind, QuerySet, load_query_set

DEFAULT_OUTPUT = Path("reports/eval")


def register(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    root = commands.add_parser("entity-link", help="E9: entity linking with/without Han-Viet")
    steps = root.add_subparsers(dest="entity_command", required=True)
    build = steps.add_parser("build", help="generate the query set from the entity store")
    build.add_argument("--corpus-version", required=True)
    build.add_argument("--ingestion-dir", type=Path)
    build.add_argument("--size", type=int, default=DEFAULT_SIZE, help="entities to sample")
    build.add_argument("--output", type=Path, default=DEFAULT_PATH)
    run = steps.add_parser("run", help="measure the flag on identical questions (free, no LLM)")
    run.add_argument("--queries", type=Path, default=DEFAULT_PATH)
    run.add_argument("--corpus-version", help="defaults to the query set's corpus")
    run.add_argument("--ingestion-dir", type=Path)
    run.add_argument("--split", choices=[s.value for s in Split])
    run.add_argument("--limit", type=int)
    run.add_argument("--no-golden", action="store_true", help="skip the golden-question controls")
    run.add_argument(
        "--retrieval",
        action="store_true",
        help="also rank pages with local embeddings (needs the dev Qdrant with the staged corpus)",
    )
    run.add_argument("--estimate-only", "--dry-run", action="store_true", dest="estimate_only")
    run.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    for parser in (build, run):
        parser.set_defaults(handler=handle)


def select_queries(query_set: QuerySet, split: str | None, limit: int | None) -> list[EntityQuery]:
    chosen = [q for q in query_set.queries if split in (None, q.split.value)]
    return chosen[:limit] if limit else chosen


def handle(args: argparse.Namespace) -> int:
    # Imported here: reading the store pulls in app settings, which `validate` must not require.
    from evals.entity_link.execute import execute

    return execute(args)


def describe(path: Path = DEFAULT_PATH) -> int:
    """The line `validate` prints for this set."""
    query_set = load_query_set(path)
    counts = {kind: sum(q.kind is kind for q in query_set.queries) for kind in QueryKind}
    unverified = sum(not q.verified for q in query_set.queries)
    sys.stdout.write(
        f"E9 set {query_set.dataset_version} ({query_set.corpus_version}): "
        f"{counts[QueryKind.VARIANT]} variant, {counts[QueryKind.CANONICAL]} canonical, "
        f"{unverified} unverified\n"
    )
    return 0
