"""Generate the E9 query set from the structured entity store: no handwritten alias lists."""

from __future__ import annotations

import hashlib
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from app.domain.ingestion.entity_linking import EntityLinker, fold_for_matching
from app.domain.ingestion.han_viet import CHINESE_LANGUAGES, han_viet_reading
from app.domain.ingestion.knowledge import Alias, AliasKind, KnowledgeBase
from evals.dataset import Split
from evals.entity_link.dataset import NAME_SLOT, EntityQuery, QueryKind, QuerySet, Style

UNVERIFIED = "unverified"
GENERATOR = "python -m evals entity-link build"
DEFAULT_SIZE = 120
HOLDOUT_EVERY = 4
# Question frames only: the name slot is filled from the store, so no alias is written by hand.
DEFAULT_FRAMES = (
    "{name} là ai?",
    "Cho em hỏi về {name} với",
    "{name} có vai trò gì trong câu chuyện?",
)


@dataclass(frozen=True)
class Reading:
    reading: str
    entity: str
    language: str
    name: str


def _sort_key(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def derive_readings(knowledge: KnowledgeBase) -> list[Reading]:
    """Han-Viet readings of stored Chinese names; one shared by several entities is dropped."""
    found: dict[str, dict[str, Reading]] = defaultdict(dict)
    for alias in knowledge.aliases:
        language = alias.evidence[0] if alias.evidence else ""
        if alias.kind != AliasKind.OTHER_LANGUAGE or language not in CHINESE_LANGUAGES:
            continue
        reading = han_viet_reading(alias.alias)
        root = alias.target.split("/")[0]
        if reading:
            found[reading].setdefault(root, Reading(reading, root, language, alias.alias))
    return [next(iter(owners.values())) for _, owners in sorted(found.items()) if len(owners) == 1]


def han_viet_aliases(readings: Iterable[Reading]) -> list[Alias]:
    """What a corpus built with KNW-009 would hold, for corpora that predate the build step."""
    return [
        Alias(r.reading, r.entity, AliasKind.HAN_VIET, UNVERIFIED, (r.language, r.name))
        for r in readings
    ]


def _linkable(readings: Iterable[Reading], knowledge: KnowledgeBase) -> list[Reading]:
    plain = EntityLinker.from_knowledge(knowledge)
    return [r for r in readings if plain.own_pages([r.entity]) and len(r.reading) >= 4]


def _type_of(knowledge: KnowledgeBase) -> dict[str, str]:
    return {
        entity.title.split("/")[0]: entity.entity_type or "other" for entity in knowledge.entities
    }


def pick_readings(
    readings: Sequence[Reading], knowledge: KnowledgeBase, size: int
) -> list[Reading]:
    """Round-robin over entity types in hash order, so one type cannot fill the whole set."""
    kinds = _type_of(knowledge)
    by_type: dict[str, list[Reading]] = defaultdict(list)
    for reading in sorted(readings, key=lambda r: _sort_key(r.entity)):
        by_type[kinds.get(reading.entity, "other")].append(reading)
    chosen: list[Reading] = []
    queues = [by_type[name] for name in sorted(by_type)]
    while len(chosen) < size and any(queues):
        for queue in queues:
            if queue and len(chosen) < size:
                chosen.append(queue.pop(0))
    return chosen


def _split_of(index: int) -> Split:
    return Split.HOLDOUT if index % HOLDOUT_EVERY == HOLDOUT_EVERY - 1 else Split.DEV


def _entity_queries(
    index: int, reading: Reading, frames: Sequence[str], counter: dict[QueryKind, int]
) -> list[EntityQuery]:
    frame = frames[index % len(frames)]
    split = _split_of(index)
    specs = (
        (QueryKind.VARIANT, Style.ACCENTED, reading.reading),
        (QueryKind.VARIANT, Style.PLAIN, fold_for_matching(reading.reading)),
        (QueryKind.CANONICAL, Style.CANONICAL, reading.entity),
    )
    queries = []
    for kind, style, surface in specs:
        counter[kind] += 1
        number = counter[kind]
        is_variant = kind is QueryKind.VARIANT
        queries.append(
            EntityQuery(
                id=f"e9-{kind.value}-{number:03d}",
                kind=kind,
                style=style,
                query=frame.replace(NAME_SLOT, surface),
                entity=reading.entity,
                surface=surface,
                split=split,
                source_language=reading.language if is_variant else "",
                source_name=reading.name if is_variant else "",
            )
        )
    return queries


def build_query_set(
    knowledge: KnowledgeBase,
    corpus_version: str,
    *,
    size: int = DEFAULT_SIZE,
    frames: Sequence[str] = DEFAULT_FRAMES,
) -> QuerySet:
    chosen = pick_readings(_linkable(derive_readings(knowledge), knowledge), knowledge, size)
    counter: dict[QueryKind, int] = dict.fromkeys(QueryKind, 0)
    queries = [
        query
        for index, reading in enumerate(chosen)
        for query in _entity_queries(index, reading, frames, counter)
    ]
    return QuerySet(
        dataset_version="entity-link-e9-0.1",
        corpus_version=corpus_version,
        generated_by=GENERATOR,
        frames=tuple(frames),
        queries=tuple(queries),
    )
