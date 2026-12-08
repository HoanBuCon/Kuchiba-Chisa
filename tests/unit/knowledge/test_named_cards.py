"""ADV-001, KNW-001: item and location pages with no text chunks are answered from their card."""

from __future__ import annotations

import pytest

from app.domain.ingestion.knowledge import STRUCTURED_ONLY, Alias, Entity, KnowledgeBase
from app.domain.services.knowledge.advanced_retrieval import AdvancedRetrieval
from app.domain.services.knowledge.lore_search import LoreSearchResult
from app.domain.services.knowledge.question_router import QuestionRouter
from app.domain.services.knowledge.structured_tools import StructuredTools


def _card(page_id: int, title: str, **fields: str) -> Entity:
    return Entity(page_id, title, STRUCTURED_ONLY, fields, None, None, None, None)


KNOWLEDGE = KnowledgeBase(
    entities=(
        _card(6066, "Goldenback Frog", type="Medicinal Material", source1="Sold by Huayu"),
        _card(4431, "Pecok Flower", source1="Sold by Koko", source2="Taoyuan Vale"),
        _card(1014, "The Grand Library", location="Jinzhou (Area) - Jinzhou - Huanglong"),
        _card(77, "Rest", type="Furniture"),
        _card(78, "The Black Shores", map="Solaris-3"),
        _card(79, "Information Broker", name="Information Broker", type="Original"),
        _card(80, "The Old", source1="x"),
    ),
    aliases=(Alias("Grand Library", "The Grand Library", "redirect", "high"),),
    glossary=(),
    quests=(),
    locations=(),
)
ROUTER = QuestionRouter(KNOWLEDGE)


@pytest.mark.parametrize(
    ("text", "title"),
    [
        ("Where can I get Pecok Flower?", "Pecok Flower"),
        ("Goldenback Frog là loại vật phẩm gì và mua ở đâu?", "Goldenback Frog"),
        ("goldenback frog mua o dau", "Goldenback Frog"),
        ("Which area does The Grand Library belong to?", "The Grand Library"),
        ("Where is the Grand Library?", "The Grand Library"),
    ],
)
def test_router_names_structured_only_pages(text: str, title: str) -> None:
    assert ROUTER.route((text,), ()).named_cards == (title,)


def test_a_single_common_word_never_names_a_page() -> None:
    assert ROUTER.route(("I want to rest here",), ()).named_cards == ()
    assert ROUTER.route(("Where can I get Rest?",), ()).named_cards == ()


class _Search:
    def __init__(self, strong: bool) -> None:
        self._strong = strong

    async def search(self, question, budget=None, *, english=None, relaxed=False):
        return LoreSearchResult((), english or question, (), (), self._strong)


def _flow(strong: bool) -> AdvancedRetrieval:
    return AdvancedRetrieval(
        _Search(strong),  # type: ignore[arg-type]
        StructuredTools(KNOWLEDGE, "v1"),
        ROUTER,
        None,  # type: ignore[arg-type]
    )


async def test_weak_search_answers_from_the_named_card_instead_of_abstaining() -> None:
    found = await _flow(strong=False).retrieve("Which area does The Grand Library belong to?")

    assert not found.abstain
    assert "Jinzhou" in found.evidence[0].text
    assert found.evidence[0].provenance.collection == "kb_entities"


async def test_strong_search_leaves_evidence_alone_unless_asked_where_to_get_it() -> None:
    plain = await _flow(strong=True).retrieve("Tell me about The Grand Library")
    where = await _flow(strong=True).retrieve("Where can I get Pecok Flower?")

    assert plain.evidence == ()
    assert "Sold by Koko" in where.evidence[0].text


def test_pages_without_an_item_or_place_field_and_all_common_words_are_not_named() -> None:
    assert ROUTER.route(("What does the Information Broker do?",), ()).named_cards == ()
    assert ROUTER.route(("the old way",), ()).named_cards == ()


class _NoDialogue:
    async def search(self, *args, **kwargs):
        return []


async def test_card_beside_another_entity_is_context_not_an_answer() -> None:
    class Found(_Search):
        async def search(self, question, budget=None, *, english=None, relaxed=False):
            return LoreSearchResult((), question, ("Jiyan",), (), False)

    flow = AdvancedRetrieval(
        Found(False),  # type: ignore[arg-type]
        StructuredTools(KNOWLEDGE, "v1"),
        ROUTER,
        _NoDialogue(),  # type: ignore[arg-type]
    )

    found = await flow.retrieve("Why did Jiyan go to The Black Shores?")

    assert found.abstain


async def test_card_beside_another_entity_still_answers_an_acquisition_question() -> None:
    found = await _flow(strong=False).retrieve("Where can I get Pecok Flower?")

    assert not found.abstain
