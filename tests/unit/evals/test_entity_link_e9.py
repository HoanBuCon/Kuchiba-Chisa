"""E9: generated Han-Viet queries, the flag A/B, retrieval deltas and the KNW-009 verdict."""

import argparse
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.domain.ingestion.han_viet import han_viet_reading
from app.domain.ingestion.han_viet_data import HAN_VIET_READINGS
from app.domain.ingestion.knowledge import Alias, AliasKind, Entity, KnowledgeBase
from evals.dataset import Category, GoldenCase, Language, PageRef, Split, Turn
from evals.entity_link import cli, execute, measure
from evals.entity_link.build import (
    DEFAULT_FRAMES,
    build_query_set,
    derive_readings,
    han_viet_aliases,
    pick_readings,
)
from evals.entity_link.dataset import EntityQuery, QueryKind, load_query_set
from evals.entity_link.report import APPROVE, KEEP_OFF, verdict_for
from evals.gates import evaluate_entity_link_gates

CHARS = list(HAN_VIET_READINGS)


def _name(first: int, second: int) -> str:
    """A two-character Chinese name built from the generated Unihan map, never typed by hand."""
    return CHARS[first] + CHARS[second]


def _entity(page_id: int, title: str, kind: str = "resonator") -> Entity:
    return Entity(page_id, title, kind, {}, None, None, None, None)


def _zh(name: str, target: str, language: str = "Chinese (T)") -> Alias:
    return Alias(name, target, AliasKind.OTHER_LANGUAGE, "high", (language,))


def _knowledge(extra_aliases: tuple[Alias, ...] = ()) -> KnowledgeBase:
    entities = (
        _entity(1, "Zephyra"),
        _entity(2, "Zephyra/Backstory", "voicelines"),
        _entity(3, "Orlandia", "npc"),
        _entity(4, "Marvelle", "npc"),
        _entity(5, "Weaponry", "terminology"),
    )
    aliases = (
        _zh(_name(0, 1), "Zephyra"),
        _zh(_name(2, 3), "Orlandia"),
        _zh(_name(4, 5), "Marvelle"),
        _zh(_name(6, 7), "Weaponry"),
        _zh("English Name", "Zephyra", "English"),
        *extra_aliases,
    )
    return KnowledgeBase(entities, aliases, (), (), ())


def test_readings_come_from_stored_chinese_names_only() -> None:
    readings = {r.entity: r.reading for r in derive_readings(_knowledge())}

    assert readings["Zephyra"] == han_viet_reading(_name(0, 1))
    assert set(readings) == {"Zephyra", "Orlandia", "Marvelle", "Weaponry"}


def test_a_reading_shared_by_two_entities_names_none() -> None:
    clash = (_zh(_name(0, 1), "Orlandia"),)

    readings = {r.entity for r in derive_readings(_knowledge(clash))}

    assert "Zephyra" not in readings and "Orlandia" in readings


def test_derived_aliases_are_unverified_han_viet() -> None:
    aliases = han_viet_aliases(derive_readings(_knowledge()))

    assert {a.kind for a in aliases} == {AliasKind.HAN_VIET}
    assert {a.confidence for a in aliases} == {"unverified"}


def test_the_query_set_has_two_variants_and_one_control_per_entity() -> None:
    query_set = build_query_set(_knowledge(), "v1", size=3)

    kinds = [q.kind for q in query_set.queries]
    assert kinds.count(QueryKind.VARIANT) == 6 and kinds.count(QueryKind.CANONICAL) == 3
    variant = next(q for q in query_set.queries if q.kind is QueryKind.VARIANT)
    assert variant.source_name and variant.source_language
    assert all(not q.verified for q in query_set.queries)
    assert any(q.split is Split.DEV for q in query_set.queries)


def test_the_query_set_is_deterministic() -> None:
    assert build_query_set(_knowledge(), "v1", size=4) == build_query_set(
        _knowledge(), "v1", size=4
    )


def test_picking_spreads_over_entity_types() -> None:
    knowledge = _knowledge()
    readings = derive_readings(knowledge)

    chosen = pick_readings(readings, knowledge, 3)

    kinds = {e.title: e.entity_type for e in knowledge.entities}
    assert len({kinds[r.entity] for r in chosen}) == 3


def test_plain_variants_are_the_folded_reading() -> None:
    plain = next(
        q for q in build_query_set(_knowledge(), "v1", size=1).queries if q.style.value == "plain"
    )

    assert plain.surface == plain.surface.casefold() and plain.surface.isascii()


def test_a_variant_without_provenance_is_rejected() -> None:
    with pytest.raises(ValidationError, match="Chinese name"):
        EntityQuery(
            id="e9-variant-001", kind=QueryKind.VARIANT, style="accented", query="q",
            entity="X", surface="s",
        )  # fmt: skip


def test_the_shipped_set_is_generated_unverified_and_unique() -> None:
    query_set = load_query_set()

    assert query_set.generated_by.startswith("python -m evals entity-link build")
    assert not any(q.verified for q in query_set.queries)
    assert all("{" not in q.query for q in query_set.queries)
    assert len(query_set.queries) == 360


def _pairs(extra: tuple[Alias, ...] = ()) -> list[measure.LinkedPair]:
    knowledge = _knowledge(extra)
    queries = list(build_query_set(knowledge, "v1", size=4).queries)
    off, on = measure.build_linkers(knowledge)
    return measure.link_pairs(measure.query_probes(queries), off, on)


def test_variants_link_only_with_the_flag_and_controls_link_either_way() -> None:
    links = measure.summarize_links(_pairs())

    assert (links["variant"].hit_off, links["variant"].hit_on) == (0.0, 1.0)
    assert (links["canonical"].hit_off, links["canonical"].hit_on) == (1.0, 1.0)
    assert links["canonical"].changed == 0 and links["variant"].new_wrong == 0


def test_a_golden_question_that_gains_an_unexplained_link_is_a_new_wrong_link() -> None:
    knowledge = _knowledge()
    reading = next(r for r in derive_readings(knowledge) if r.entity == "Weaponry")
    case = GoldenCase(
        id="lore-001",
        category=Category.LORE_SINGLE_HOP,
        language=Language.VI,
        turns=(Turn(message=f"Cho em hỏi {reading.reading} nhé"),),
        expected_facts=(("x",),),
        relevant_pages=(PageRef(title="Zephyra", pageid=1),),
        verified=True,
    )
    off, on = measure.build_linkers(knowledge)

    pair = measure.link_pairs(measure.golden_probes([case], knowledge), off, on)[0]

    assert pair.off == () and pair.on == ("Weaponry",)
    assert pair.introduced_wrong == ("Weaponry",)
    group = measure.summarize_links([pair])["golden"]
    assert (group.n, group.new_wrong, group.hit_on) == (1, 1, None)
    assert measure.new_wrong_examples([pair], 5)[0]["id"] == "lore-001"


def test_an_introduced_link_to_a_relevant_page_is_not_confusion() -> None:
    knowledge = _knowledge()
    reading = next(r for r in derive_readings(knowledge) if r.entity == "Weaponry")
    case = GoldenCase(
        id="lore-002",
        category=Category.LORE_SINGLE_HOP,
        language=Language.VI,
        turns=(Turn(message=f"{reading.reading} là gì"),),
        expected_facts=(("x",),),
        relevant_pages=(PageRef(title="Weaponry", pageid=5),),
    )
    off, on = measure.build_linkers(knowledge)

    pair = measure.link_pairs(measure.golden_probes([case], knowledge), off, on)[0]

    assert pair.introduced == ("Weaponry",) and pair.introduced_wrong == ()


class FakeRetriever:
    """Flag on finds the entity page first; flag off buries it, except for one control."""

    def __init__(self, pages_by_text: dict[str, int]) -> None:
        self._pages = pages_by_text

    async def ranked_pages(self, text: str, *, han_viet: bool) -> list[int]:
        page = self._pages.get(text)
        if page is None:
            return [90, 91]
        return [page, 99] if han_viet else [90, 91, 92, 93, 94, 95, page]


async def test_retrieval_metrics_compare_the_flag_on_the_same_questions() -> None:
    knowledge = _knowledge()
    probes = measure.query_probes(build_query_set(knowledge, "v1", size=4).queries)
    probes = measure.with_relevant_pages(probes, measure.entity_pages(knowledge))
    variant = next(p for p in probes if p.kind == "variant" and "Zephyra" in p.required)
    retriever = FakeRetriever({variant.text: 1})

    pairs = await measure.retrieve_pairs([variant], retriever)
    group = measure.summarize_retrieval(pairs)["variant"]

    assert variant.pages == (1, 2)
    assert (group.hit_off, group.hit_on) == (0.0, 1.0)
    assert group.recall_on == 0.5 and group.mrr_on == 1.0 and group.mrr_off == pytest.approx(1 / 7)
    assert group.regressed == 0


async def test_a_question_that_ranks_lower_with_the_flag_counts_as_regressed() -> None:
    probe = measure.Probe("c1", "canonical", "q", frozenset({"Z"}), pages=(1,))

    class Worse:
        async def ranked_pages(self, text: str, *, han_viet: bool) -> list[int]:
            return [90, 1] if han_viet else [1]

    pairs = await measure.retrieve_pairs(
        [probe, measure.Probe("n", "golden", "q2", frozenset())], Worse()
    )

    assert len(pairs) == 1  # a question with no relevant pages cannot be ranked
    assert measure.summarize_retrieval(pairs)["canonical"].regressed == 1


def test_recall_counts_the_entity_pages_found_in_the_top_five() -> None:
    assert measure.recall_at_k([1, 9, 2], frozenset({1, 2, 3}), 5) == pytest.approx(2 / 3)
    assert measure.recall_at_k([1], frozenset(), 5) == 0.0


def test_gates_need_a_clean_run_and_a_gain_to_approve_the_flag() -> None:
    clean = evaluate_entity_link_gates(300, 0, (100, 0))
    dirty = evaluate_entity_link_gates(300, 3, (100, 1))

    assert all(g.passed for g in clean) and not any(g.passed for g in dirty)
    assert verdict_for(clean, 0.5)[0] == APPROVE
    assert verdict_for(clean, 0.0)[0] == KEEP_OFF
    verdict, reasons = verdict_for(dirty, 0.9)
    assert verdict == KEEP_OFF and len(reasons) == 2


def test_a_small_sample_reports_but_does_not_block() -> None:
    assert evaluate_entity_link_gates(10, 0)[0].blocking is False
    assert evaluate_entity_link_gates(0, 0)[0].passed is False


class FakeStore:
    def __init__(self, directory: Path) -> None:
        self.directory = directory

    def read_knowledge(self, version: str) -> KnowledgeBase:
        return _knowledge()


def _args(tmp_path: Path, **fields: object) -> argparse.Namespace:
    base = {
        "entity_command": "run", "queries": cli.DEFAULT_PATH, "corpus_version": "v1",
        "ingestion_dir": tmp_path, "split": None, "limit": 20, "no_golden": True,
        "retrieval": False, "estimate_only": False, "output": tmp_path / "out",
    }  # fmt: skip
    return argparse.Namespace(**(base | fields))


def test_estimate_only_reads_nothing_but_the_store_and_costs_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    monkeypatch.setattr(execute, "FileGoldStore", FakeStore)

    code = execute.execute(_args(tmp_path, estimate_only=True))

    assert code == 0 and "cost 0 USD" in capsys.readouterr().out
    assert not (tmp_path / "out").exists()


def test_a_run_writes_the_report_with_the_verdict(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(execute, "FileGoldStore", FakeStore)

    assert execute.execute(_args(tmp_path, no_golden=False, limit=30)) == 0

    report = json.loads(next((tmp_path / "out").glob("*.json")).read_text(encoding="utf-8"))
    assert report["verdict"] in {APPROVE, KEEP_OFF}
    assert set(report["links"]) >= {"variant", "golden"}


class FakeStaged:
    """Stands in for the Qdrant-backed retriever: every question ranks the same page."""

    def __init__(self, *args: object) -> None:
        self.closed = False

    async def ranked_pages(self, text: str, *, han_viet: bool) -> list[int]:
        return [1]

    async def aclose(self) -> None:
        self.closed = True


def test_a_retrieval_run_reports_both_flag_states_offline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(execute, "FileGoldStore", FakeStore)
    monkeypatch.setattr(execute, "StagedRetriever", FakeStaged)

    assert execute.execute(_args(tmp_path, retrieval=True, limit=30)) == 0

    report = json.loads(next((tmp_path / "out").glob("*.json")).read_text(encoding="utf-8"))
    assert len(report["gates"]) == 2 and report["retrieval"] is not None


def test_filters_select_by_split_and_limit() -> None:
    query_set = load_query_set()

    chosen = cli.select_queries(query_set, "holdout", 5)

    assert len(chosen) == 5 and {q.split.value for q in chosen} == {"holdout"}
    assert len(DEFAULT_FRAMES) == 3
