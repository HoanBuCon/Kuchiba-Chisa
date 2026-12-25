"""Builds and runs E9; imported lazily because reading the store needs the runtime env."""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import UTC, datetime
from pathlib import Path

import yaml

from app.domain.ingestion.knowledge import KnowledgeBase
from app.infrastructure.ingestion.gold.gold_store import FileGoldStore
from evals.dataset import load_golden_set
from evals.entity_link import measure
from evals.entity_link.build import build_query_set, derive_readings, han_viet_aliases
from evals.entity_link.cli import select_queries
from evals.entity_link.dataset import load_query_set
from evals.entity_link.report import EntityLinkReport, verdict_for, write_report
from evals.entity_link.retriever import StagedRetriever, ingestion_dir
from evals.gates import evaluate_entity_link_gates, exit_code_for

GOLDEN_PATH = Path("data/evaluations/golden_v2/golden_v2.yaml")
EXAMPLE_LIMIT = 25
EXIT_NO_QUESTION = 2
HEADER = (
    "# E9 query set (KNW-009), generated from the entity store; never edit by hand.\n"
    "# Han-Viet readings come from the stored Chinese names; the frames carry no names.\n"
    "# Every query is unverified until the owner reads the set.\n"
)


def _say(text: str) -> None:
    sys.stdout.write(text + "\n")


def build(args: argparse.Namespace) -> int:
    knowledge = FileGoldStore(ingestion_dir(args.ingestion_dir)).read_knowledge(args.corpus_version)
    query_set = build_query_set(knowledge, args.corpus_version, size=args.size)
    document = yaml.safe_dump(
        query_set.model_dump(mode="json"), allow_unicode=True, sort_keys=False, width=100
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(HEADER + document, encoding="utf-8")
    _say(f"Wrote {len(query_set.queries)} queries for {args.corpus_version} to {args.output}")
    return 0


def _notes(knowledge: KnowledgeBase) -> list[str]:
    stored = sum(alias.kind == "han_viet" for alias in knowledge.aliases)
    derived = len(han_viet_aliases(derive_readings(knowledge)))
    return [
        f"The corpus store holds {stored} Han-Viet aliases; the run used {derived} derived from "
        "its stored Chinese names, as a KNW-009 corpus build would.",
        "Retrieval, when measured, searches the question as written (no English translation), "
        "so it isolates the entity channel the flag changes.",
    ]


async def _retrieval(
    probes: list[measure.Probe], knowledge: KnowledgeBase, version: str
) -> tuple[dict[str, measure.RetrievalGroup], tuple[int, int]]:
    retriever = StagedRetriever(knowledge, version, han_viet_aliases(derive_readings(knowledge)))
    try:
        measured = measure.with_relevant_pages(probes, measure.entity_pages(knowledge))
        pairs = await measure.retrieve_pairs(measured, retriever)
    finally:
        await retriever.aclose()
    groups = measure.summarize_retrieval(pairs)
    return groups, (len(pairs), sum(group.regressed for group in groups.values()))


def _variant_gain(links: dict[str, measure.LinkGroup]) -> float | None:
    variant = links.get(measure.VARIANT)
    if variant is None or variant.hit_on is None or variant.hit_off is None:
        return None
    return variant.hit_on - variant.hit_off


async def _run(args: argparse.Namespace) -> int:
    query_set = load_query_set(args.queries)
    version = args.corpus_version or query_set.corpus_version
    knowledge = FileGoldStore(ingestion_dir(args.ingestion_dir)).read_knowledge(version)
    queries = select_queries(query_set, args.split, args.limit)
    cases = [] if args.no_golden else list(load_golden_set(args.golden).cases)
    probes = measure.query_probes(queries) + measure.golden_probes(cases, knowledge)
    if not probes:
        _say("No question matches the filters.")
        return EXIT_NO_QUESTION
    _say(
        f"E9 on {version}: {len(queries)} queries, {len(cases)} golden controls, retrieval "
        f"{'on' if args.retrieval else 'off'}; cost 0 USD (no LLM, no paid API)"
    )
    if args.estimate_only:
        return 0
    off, on = measure.build_linkers(knowledge)
    pairs = measure.link_pairs(probes, off, on)
    links = measure.summarize_links(pairs)
    retrieval, counts = (
        await _retrieval(probes, knowledge, version) if args.retrieval else (None, None)
    )
    gates = evaluate_entity_link_gates(
        len(pairs), sum(bool(pair.introduced_wrong) for pair in pairs), counts
    )
    verdict, reasons = verdict_for(gates, _variant_gain(links))
    report = EntityLinkReport(
        dataset_version=query_set.dataset_version,
        corpus_version=version,
        generated_at=datetime.now(UTC).isoformat(timespec="seconds"),
        links=links,
        gates=gates,
        verdict=verdict,
        reasons=reasons,
        examples=measure.new_wrong_examples(pairs, EXAMPLE_LIMIT),
        retrieval=retrieval,
        unverified_queries=sum(not query.verified for query in queries),
        notes=_notes(knowledge),
    )
    stem = f"entity-link-e9-{version}-{datetime.now(UTC):%Y%m%dT%H%M%SZ}"
    json_path, markdown_path = write_report(report, args.output, stem)
    _say(f"Verdict {verdict}. Report: {markdown_path} ({json_path.name})")
    return exit_code_for(gates)


def execute(args: argparse.Namespace) -> int:
    if args.entity_command == "build":
        return build(args)
    args.golden = GOLDEN_PATH
    return asyncio.run(_run(args))
