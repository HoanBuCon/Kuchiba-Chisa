"""Citations v2: snapshot fields, structured web sources and web trust tiers (GRD-005, ADV-013)."""

from __future__ import annotations

import asyncio
import json
from dataclasses import asdict, replace
from typing import Any, cast

import pytest

from app.application.chat_turns import STATUS_BOUNDARY_REFUSED
from app.application.turns.answers import with_web_sources
from app.domain.interfaces.web_search import WebSearchHit
from app.domain.models.evidence import (
    Evidence,
    EvidenceAccess,
    EvidenceProvenance,
    EvidenceScore,
)
from app.domain.services.chisa_voice import WEB_SOURCES_LEAD
from app.domain.services.knowledge.composer import (
    CitationSnapshot,
    ComposedAnswer,
    GroundedComposer,
    tier_label,
    web_citation,
)
from app.domain.services.knowledge.web_context import (
    TIER_COMMUNITY,
    TIER_WEB_OFFICIAL,
    TIER_WEB_WIKI,
    WebContext,
    WebSettings,
    WebSource,
    parse_community_sources,
)

OFFICIAL = "wutheringwaves.kurogames.com"
WIKI = "wutheringwaves.fandom.com"
REDDIT = "reddit.com/r/WutheringWaves"


def _evidence(collection: str, source_id: str = "https://w/Chisa") -> Evidence:
    return Evidence(
        evidence_id=f"{collection}:1",
        kind="lore",
        text="Chisa is a student.",
        provenance=EvidenceProvenance(
            source_id=source_id,
            source_type="wiki",
            collection=collection,
            source_title="Chisa",
            section_id="Profile > Background",
        ),
        access=EvidenceAccess(scope="public"),
        score=EvidenceScore(final=0.9),
    )


@pytest.mark.parametrize(
    ("collection", "tier"),
    [
        ("lore_canon", "canon"),
        ("lore_dialogue", "dialogue"),
        ("kb_entities", "structured"),
        ("kb_items", "structured"),
    ],
)
def test_corpus_tier_comes_from_the_collection(collection: str, tier: str) -> None:
    assert tier_label(_evidence(collection)) == tier


def test_listed_answers_carry_v2_fields_only_under_the_flag() -> None:
    listed = [_evidence("kb_entities"), _evidence("lore_canon", source_id="chunk-7")]

    on = GroundedComposer(cast(Any, None), cast(Any, None), citations_v2=True).compose_list(listed)
    off = GroundedComposer(cast(Any, None), cast(Any, None)).compose_list(listed)

    first, second = on.citations
    assert (first.index, first.title, first.url, first.section, first.tier) == (
        1,
        "Chisa",
        "https://w/Chisa",
        "Profile > Background",
        "structured",
    )
    assert (second.index, second.url) == (2, None)
    assert all(c.index is None and c.tier is None for c in off.citations)


def test_snapshot_round_trips_and_old_records_still_load() -> None:
    snapshot = CitationSnapshot(
        "wiki:1",
        "https://w/P",
        "wiki",
        "v1",
        "Fact.",
        3,
        index=1,
        title="P",
        url="https://w/P",
        tier="canon",
        image={"url": "/api/v2/images/x", "alt": "P"},
    )

    stored = json.loads(json.dumps(asdict(snapshot)))
    legacy = {k: v for k, v in stored.items() if k in {"evidence_id", "title_or_url", "quote"}}

    assert CitationSnapshot(**stored) == snapshot
    old = {**legacy, "source_kind": "wiki", "corpus_version": None}
    assert CitationSnapshot(**old).index is None


def _answer(*, status: str = "answered", abstained: bool = False) -> ComposedAnswer:
    cited = CitationSnapshot("wiki:1", "https://w/P", "wiki", "v1", "Fact.", index=1)
    return ComposedAnswer("Câu trả lời [1].", abstained, (cited,), status=status)


SOURCES = (
    WebSource("News  1", f"https://{OFFICIAL}/news/1", TIER_WEB_OFFICIAL),
    WebSource("Wiki", f"https://{WIKI}/wiki/X", TIER_WEB_WIKI),
)


def test_structured_web_sources_continue_the_numbering_and_leave_the_text_alone() -> None:
    result = with_web_sources(_answer(), SOURCES, structured=True)

    assert result.text == "Câu trả lời [1]."
    assert WEB_SOURCES_LEAD not in result.text
    web = result.citations[1:]
    assert [(c.index, c.tier, c.quote) for c in web] == [
        (2, TIER_WEB_OFFICIAL, ""),
        (3, TIER_WEB_WIKI, ""),
    ]
    assert web[0].title == "News 1"
    assert web[0].url == f"https://{OFFICIAL}/news/1"
    assert web[0].source_kind == "web"


def test_a_web_source_the_answer_cited_keeps_its_number_and_is_not_listed_twice() -> None:
    cited = web_citation(SOURCES[1], 2)
    answer = replace(_answer(), citations=(*_answer().citations, cited))

    result = with_web_sources(answer, SOURCES, structured=True)

    assert [(c.index, c.tier) for c in result.citations] == [
        (1, None),
        (2, TIER_WEB_WIKI),
        (3, TIER_WEB_OFFICIAL),
    ]


def test_web_sources_keep_the_text_block_without_the_flag() -> None:
    result = with_web_sources(_answer(), SOURCES)

    assert WEB_SOURCES_LEAD in result.text
    assert len(result.citations) == 1


@pytest.mark.parametrize(
    "answer", [_answer(abstained=True), _answer(status=STATUS_BOUNDARY_REFUSED)]
)
def test_no_web_citations_for_abstained_or_refused_answers(answer: ComposedAnswer) -> None:
    assert with_web_sources(answer, SOURCES, structured=True) == answer


class Search:
    def __init__(self, urls: list[str]) -> None:
        self._urls = urls

    async def search(
        self, query: str, limit: int, domains: tuple[str, ...] = ()
    ) -> tuple[WebSearchHit, ...]:
        return tuple(WebSearchHit(url, f"T{n}", "snippet") for n, url in enumerate(self._urls))


def _find(urls: list[str], *, wide: bool = False, **settings: Any) -> Any:
    base = {"allowed_domains": ()} | settings
    web = WebContext(cast(Any, Search(urls)), WebSettings(**base))
    return asyncio.run(web.find("anything", wide=wide))


def test_hosts_are_tiered_and_unlisted_hosts_dropped() -> None:
    found = _find(
        [f"https://{OFFICIAL}/a", f"https://{WIKI}/wiki/b", "https://elsewhere.example/c"],
        official_domains=(OFFICIAL,),
        wiki_domains=(WIKI,),
    )

    assert [(s.url.split("/")[2], s.tier) for s in found.sources] == [
        (OFFICIAL, TIER_WEB_OFFICIAL),
        (WIKI, TIER_WEB_WIKI),
    ]


def test_community_path_prefix_matches_whole_segments_ignoring_case() -> None:
    found = _find(
        [
            "https://www.reddit.com/r/wutheringwaves/comments/abc",
            "https://reddit.com/r/WutheringWavesX/comments/abc",
            "https://reddit.com/r/Other/comments/abc",
            "https://reddit.com/r/WutheringWaves",
        ],
        community_sources=parse_community_sources(REDDIT),
        theory_max_results=5,
        wide=True,
    )

    assert [s.url for s in found.sources] == [
        "https://www.reddit.com/r/wutheringwaves/comments/abc",
        "https://reddit.com/r/WutheringWaves",
    ]
    assert {s.tier for s in found.sources} == {TIER_COMMUNITY}
    assert found.texts[0].startswith("[community post: player speculation, not canon]")


def test_a_community_entry_without_a_path_is_ignored() -> None:
    parsed = parse_community_sources("reddit.com, reddit.com/r/A")

    assert [(c.host, c.path) for c in parsed] == [("reddit.com", ("r", "a"))]


def test_legacy_allowlist_is_wiki_tier_unless_the_host_is_official() -> None:
    found = _find(
        [f"https://{OFFICIAL}/a", "https://legacy.example/wiki/b"],
        allowed_domains=(OFFICIAL, "legacy.example"),
        official_domains=(OFFICIAL,),
    )

    assert [s.tier for s in found.sources] == [TIER_WEB_OFFICIAL, TIER_WEB_WIKI]


def test_default_web_source_tier_is_wiki() -> None:
    assert WebSource("t", "u").tier == TIER_WEB_WIKI


class Images:
    def __init__(self) -> None:
        self.asked: list[str] = []

    def for_entity(self, title: str) -> dict[str, Any]:
        self.asked.append(title)
        return {"url": f"/api/v2/images/{title}"}


def test_only_entity_collection_sources_get_an_image() -> None:
    from app.application.chat_turns import AdvancedTurnService
    from app.domain.services.knowledge.advanced_retrieval import AdvancedEvidence

    entity = _evidence("kb_entities", source_id="Chisa")
    canon = _evidence("lore_canon")
    found = AdvancedEvidence((entity, canon), "q", False, False, ())
    images = Images()
    service = AdvancedTurnService(
        cast(Any, None), cast(Any, None), cast(Any, None),
        images=cast(Any, images), citations_v2=True,
    )
    cited = tuple(CitationSnapshot(e.evidence_id, "t", "wiki", None, "q") for e in (entity, canon))

    result = service._illustrator.with_citation_images(ComposedAnswer("x", False, cited), found)

    assert [c.image for c in result.citations] == [{"url": "/api/v2/images/Chisa"}, None]
    assert images.asked == ["Chisa"]
