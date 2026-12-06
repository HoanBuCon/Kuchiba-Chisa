"""Deterministic entity linking for questions, built from the corpus knowledge base (ADV-002)."""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable, Mapping

from app.domain.ingestion.knowledge import Alias, AliasKind, KnowledgeBase, has_corpus_text

MIN_NAME_LENGTH = 4
HIGH_CONFIDENCE = "high"


def fold_for_matching(text: str) -> str:
    """Users type without diacritics or case; "chisa hoc o dau" must still find "Chisa"."""
    decomposed = unicodedata.normalize("NFD", text.casefold().replace("đ", "d"))
    return "".join(c for c in decomposed if not unicodedata.combining(c))


class EntityLinker:
    """Longest name wins, so "Black Shores Archipelago" is not read as "Black Shores"."""

    def __init__(self, names: Mapping[str, str], pages: Mapping[str, tuple[str, ...]]) -> None:
        self._names: dict[str, str] = {}
        for name, target in names.items():
            # Names arrive most trusted first, so a folded collision keeps the earlier one.
            self._names.setdefault(fold_for_matching(name), target)
        self._pages = pages
        ordered = sorted(self._names, key=lambda name: (-len(name), name))
        alternation = "|".join(map(re.escape, ordered))
        self._pattern = re.compile(rf"(?<!\w)(?:{alternation})(?!\w)" if ordered else r"(?!)")

    @classmethod
    def from_knowledge(
        cls,
        knowledge: KnowledgeBase,
        extra_aliases: Iterable[Alias] = (),
        *,
        use_han_viet: bool = False,
    ) -> EntityLinker:
        """Han-Viet aliases are unverified (KNW-009), so they link only when explicitly enabled."""
        pages: dict[str, list[str]] = defaultdict(list)
        for entity in filter(has_corpus_text, knowledge.entities):
            pages[entity.title.split("/")[0]].append(entity.title)
        names = {root: root for root in pages if len(root) >= MIN_NAME_LENGTH}
        aliases = (*extra_aliases, *knowledge.aliases)
        trusted = (a for a in aliases if a.confidence == HIGH_CONFIDENCE)
        # Han-Viet comes last so a real name or alias always wins a collision.
        han_viet = (a for a in aliases if use_han_viet and a.kind == AliasKind.HAN_VIET)
        for alias in (*trusted, *han_viet):
            if len(alias.alias) >= MIN_NAME_LENGTH and alias.target in pages:
                names.setdefault(alias.alias, alias.target)
        return cls(names, {root: tuple(titles) for root, titles in pages.items()})

    def link(self, question: str) -> tuple[str, ...]:
        found = self._pattern.findall(fold_for_matching(question))
        return tuple(dict.fromkeys(self._names[name] for name in found))

    def own_pages(self, entities: Iterable[str]) -> tuple[str, ...]:
        """An entity's main page and its subpages (Backstory, Voicelines...)."""
        return tuple(title for entity in entities for title in self._pages.get(entity, ()))
