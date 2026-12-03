"""Page families: declarative rules that decide whether and how a wiki page is ingested."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace


@dataclass(frozen=True)
class FamilyRule:
    """A page belongs to the first rule whose title suffix, category or explicit title matches."""

    name: str
    tier: str
    suffixes: tuple[str, ...] = ()
    categories: tuple[str, ...] = ()
    titles: tuple[str, ...] = ()
    # Parents whose direct subcategories also belong to the family (resolved at sync time).
    subcategory_parents: tuple[str, ...] = ()
    # Categories that veto a category match, e.g. the "Resonator" concept page is Terminology.
    excluded_categories: tuple[str, ...] = ()
    # Matched pages keep their infobox in the structured store but produce no text chunks.
    structured_only: bool = False

    def matches(self, title: str, categories: frozenset[str]) -> bool:
        if categories.intersection(self.excluded_categories):
            return False
        if title in self.titles:
            return True
        if any(title.endswith(f"/{suffix}") for suffix in self.suffixes):
            return True
        return bool(categories.intersection(self.categories))


@dataclass(frozen=True)
class FamilyCatalog:
    rules: tuple[FamilyRule, ...]
    excluded_suffixes: tuple[str, ...] = ()
    enabled_tiers: frozenset[str] = frozenset({"A"})
    # Families switched on one by one, so a tier can open partly.
    enabled_families: frozenset[str] = frozenset()

    def is_enabled(self, rule: FamilyRule) -> bool:
        return rule.tier in self.enabled_tiers or rule.name in self.enabled_families

    def with_subcategories(self, subcategories: Mapping[str, Iterable[str]]) -> FamilyCatalog:
        """Expand each rule's categories with the listed subcategories of its parents."""
        rules = tuple(
            replace(
                rule,
                categories=(
                    *rule.categories,
                    *(
                        child
                        for parent in rule.subcategory_parents
                        for child in subcategories.get(parent, ())
                    ),
                ),
            )
            for rule in self.rules
        )
        return replace(self, rules=rules)

    def classify(self, title: str, categories: Iterable[str]) -> FamilyRule | None:
        """The owning family, or None when the page has no text scope (off or structured-only)."""
        if any(title.endswith(f"/{suffix}") for suffix in self.excluded_suffixes):
            return None
        names = frozenset(category.removeprefix("Category:") for category in categories)
        for rule in self.rules:
            if self.is_enabled(rule) and rule.matches(title, names):
                return None if rule.structured_only else rule
        return None
