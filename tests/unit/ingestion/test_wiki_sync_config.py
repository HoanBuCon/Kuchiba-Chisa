"""Wiki sync config: the shipped YAML loads, classifies real titles, rejects unknown keys."""

import shutil
from datetime import timedelta

import pytest
from pydantic import ValidationError

from app.infrastructure.ingestion.wiki_sync_config import CONFIG_DIR, load_wiki_sync_config


@pytest.fixture(scope="module")
def config():
    return load_wiki_sync_config()


@pytest.mark.parametrize(
    ("title", "categories", "family"),
    [
        ("Chisa", ["Category:Resonators"], "resonator"),
        ("Resonator", ["Category:Resonators", "Category:Lore", "Category:Terminology"], "lore"),
        ("Chisa/Backstory", ["Category:Resonator Backstory"], "resonator_backstory"),
        ("Chisa/Gallery", ["Category:Resonators"], None),
        ("Some Echo", ["Category:Echoes"], "echo"),
    ],
)
def test_shipped_catalog_classifies_tiers_a_and_b(config, title, categories, family) -> None:
    rule = config.catalog.classify(title, categories)

    assert (rule.name if rule else None) == family


def test_navboxes_are_chrome_and_infoboxes_content(config) -> None:
    assert not config.classifier.is_content("Template:Resonator Navbox")
    assert config.classifier.is_content("Template:Infobox Resonator")
    assert config.classifier.is_content("Template:Never Seen Before")


def test_release_mode_only_shortens_stabilisation(config) -> None:
    assert (
        config.release_mode_policy.stabilization
        < config.policy.stabilization
        == timedelta(hours=24)
    )
    assert config.release_mode_policy.budget == config.policy.budget


def test_unknown_keys_are_rejected(tmp_path) -> None:
    for name in ("families.yaml", "templates.yaml", "sync.yaml"):
        shutil.copy(CONFIG_DIR / name, tmp_path / name)
    sync = tmp_path / "sync.yaml"
    sync.write_text(sync.read_text(encoding="utf-8") + "surprise: true\n", encoding="utf-8")

    with pytest.raises(ValidationError):
        load_wiki_sync_config(tmp_path)


def test_committed_config_enables_tier_b(config) -> None:
    assert config.catalog.enabled_tiers == frozenset({"A", "B"})
    assert config.catalog.enabled_families == frozenset()


def _tier_b(config, **override):
    from dataclasses import replace

    return replace(config.catalog, **override)


@pytest.mark.parametrize(
    ("title", "categories", "family"),
    [
        ("Some NPC", ["Category:Characters"], "npc"),
        ("Side Quest", ["Category:Quests"], "quest"),
        ("A Weapon", ["Category:Weapons"], "weapon"),
        ("An Item", ["Category:Items"], None),
        ("A Place", ["Category:Locations"], None),
    ],
)
def test_enabling_tier_b_keeps_item_and_location_structured_only(
    config, title, categories, family
) -> None:
    rule = _tier_b(config, enabled_tiers=frozenset({"A", "B"})).classify(title, categories)

    assert (rule.name if rule else None) == family


def test_enabled_families_open_a_single_family(config) -> None:
    catalog = _tier_b(config, enabled_tiers=frozenset({"A"}), enabled_families=frozenset({"npc"}))

    assert catalog.classify("Some NPC", ["Category:Characters"]).name == "npc"
    assert catalog.classify("Side Quest", ["Category:Quests"]) is None


def test_cli_page_budget_is_optional_and_must_be_positive() -> None:
    from app.interface.cli.wiki_sync import _parser

    assert _parser().parse_args(["sync"]).max_pages is None
    assert _parser().parse_args(["plan", "--max-pages", "4000"]).max_pages == 4000
    with pytest.raises(SystemExit):
        _parser().parse_args(["sync", "--max-pages", "0"])
