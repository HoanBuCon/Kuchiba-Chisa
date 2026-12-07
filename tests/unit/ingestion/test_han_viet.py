"""Han-Viet aliases (KNW-009): conservative readings, unverified aliases, opt-in linking."""

import pytest

from app.domain.ingestion.documents import CanonicalDocument
from app.domain.ingestion.entity_linking import EntityLinker
from app.domain.ingestion.han_viet import han_viet_reading
from app.domain.ingestion.knowledge import (
    Alias,
    AliasKind,
    Entity,
    KnowledgeBase,
    build_han_viet_aliases,
)
from scripts.build_han_viet_map import parse_single_readings

READINGS = {"天": "thiên", "狼": "lang", "星": "tinh"}


def _document(title: str, *other_names: tuple[str, str]) -> CanonicalDocument:
    return CanonicalDocument(1, title, 1, "lore", "v", (), other_names=other_names)


def _knowledge(*aliases: Alias, titles: tuple[str, ...] = ("Sky Wolf",)) -> KnowledgeBase:
    entities = tuple(Entity(i, t, "lore", {}, None, None, None, None) for i, t in enumerate(titles))
    return KnowledgeBase(entities, aliases, (), (), ())


def test_reading_is_title_cased_and_skips_name_separators() -> None:
    assert han_viet_reading("天·狼", READINGS) == "Thiên Lang"


def test_name_with_an_unknown_character_is_not_read_at_all() -> None:
    assert han_viet_reading("天狼X", READINGS) is None
    assert han_viet_reading("天狼月", READINGS) is None


def test_single_syllable_name_is_not_read() -> None:
    assert han_viet_reading("天", READINGS) is None


def test_polyphonic_characters_are_dropped_when_the_map_is_built() -> None:
    text = (
        "# comment\n"
        "U+5929\tkVietnamese\tthiên\n"
        "U+72FC\tkVietnamese\tlang lãng\n"
        "U+3400\tkVietnamese\tbát\n"
        "U+5929\tkMandarin\ttian\n"
    )

    assert parse_single_readings(text) == {"天": "thiên"}


def test_alias_is_unverified_and_keeps_its_source_name() -> None:
    document = _document("Sky Wolf", ("Chinese (T)", "黑海"))

    (alias,) = build_han_viet_aliases([document])

    assert (alias.alias, alias.target, alias.kind) == ("Hắc Hải", "Sky Wolf", AliasKind.HAN_VIET)
    assert alias.confidence == "unverified"
    assert alias.evidence == ("Chinese (T)", "黑海")


def test_other_languages_and_subpages_do_not_add_or_duplicate_aliases() -> None:
    documents = [
        _document("Sky Wolf", ("Japanese", "黑海"), ("Chinese (T)", "黑海")),
        _document("Sky Wolf/Backstory", ("Chinese (T)", "黑海")),
    ]

    assert [a.target for a in build_han_viet_aliases(documents)] == ["Sky Wolf"]


def test_reading_shared_by_two_pages_names_neither() -> None:
    documents = [
        _document("Sky Wolf", ("Chinese (T)", "黑海")),
        _document("Other Page", ("Chinese (S)", "黑海")),
    ]

    assert build_han_viet_aliases(documents) == []


HAN_VIET_ALIAS = Alias("Hắc Hải", "Sky Wolf", AliasKind.HAN_VIET, "unverified")


def test_unverified_alias_does_not_link_by_default() -> None:
    linker = EntityLinker.from_knowledge(_knowledge(HAN_VIET_ALIAS))

    assert linker.link("hac hai la ai") == ()


@pytest.mark.parametrize("question", ["Hắc Hải là ai?", "hac hai la ai", "HẮC HẢI"])
def test_opted_in_alias_links_with_or_without_diacritics(question: str) -> None:
    linker = EntityLinker.from_knowledge(_knowledge(HAN_VIET_ALIAS), use_han_viet=True)

    assert linker.link(question) == ("Sky Wolf",)


def test_a_real_name_wins_over_a_han_viet_alias() -> None:
    clash = Alias("Hac Hai", "Sky Wolf", AliasKind.HAN_VIET, "unverified")
    knowledge = _knowledge(clash, titles=("Sky Wolf", "Hac Hai"))

    linker = EntityLinker.from_knowledge(knowledge, use_han_viet=True)

    assert linker.link("hắc hải ở đâu") == ("Hac Hai",)


def test_other_unverified_kinds_stay_out_even_when_opted_in() -> None:
    inferred = Alias("Honami", "Sky Wolf", AliasKind.INFERRED, "inferred")

    linker = EntityLinker.from_knowledge(_knowledge(inferred), use_han_viet=True)

    assert linker.link("Honami") == ()
