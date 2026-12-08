"""CH-001 / MON-013: an Advanced turn announces its steps with fixed labels and counts only."""

import json
from typing import Any, cast
from uuid import uuid4

from app.application.chat_turns import (
    EVENT_COMPLETED,
    EVENT_EVIDENCE,
    EVENT_STARTED,
    EVENT_STEP,
    EVENT_TOKEN,
    AdvancedTurnService,
    TurnRequest,
)
from app.domain.models.evidence import (
    Evidence,
    EvidenceAccess,
    EvidenceProvenance,
    EvidenceScore,
)
from app.domain.services.chisa_voice import ADVANCED_STEP_LABELS, EVIDENCE_UNTITLED
from app.domain.services.knowledge.advanced_retrieval import AdvancedEvidence
from app.domain.services.knowledge.composer import ComposedAnswer
from app.domain.services.knowledge.lane_router import Lane
from app.domain.services.knowledge.understanding import QuestionType, Understanding, WebNeed
from tests.unit.knowledge.test_advanced_web import (
    Search,
    Understander,
    WebComposer,
    _hit,
    _web,
)
from tests.unit.test_chat_turns import EVIDENCE, Composer, Flow, Threads

QUESTION = "SECRET-QUESTION-CANARY là gì?"


async def _run(service: AdvancedTurnService) -> list:
    request = TurnRequest(owner="user-1", channel="web", message=QUESTION, turn_id=uuid4())
    return [event async for event in service.run(request)]


def _steps(events) -> list[dict[str, Any]]:
    return [event.data for event in events if event.type == EVENT_STEP]


def _trail(events) -> list[tuple[str, str]]:
    return [(step["tool"], step["status"]) for step in _steps(events)]


def _lore(source_id: str, title: str | None, collection: str = "character_lore") -> Evidence:
    return Evidence(
        evidence_id=f"wiki:{source_id}",
        kind="lore",
        text="SNIPPET-CANARY",
        provenance=EvidenceProvenance(
            source_id=source_id, source_title=title, source_type="canon", collection=collection
        ),
        access=EvidenceAccess(scope="public"),
        score=EvidenceScore(final=1.0),
    )


class _ExpandedFlow(Flow):
    async def retrieve(self, question, budget=None, *, english=None, subqueries=()):
        found = await super().retrieve(question, budget, english=english, subqueries=subqueries)
        return AdvancedEvidence(found.evidence, question, False, True, ())


class _LoreFlow(Flow):
    def __init__(self, *items: Evidence) -> None:
        super().__init__()
        self.items = items

    async def retrieve(self, question, budget=None, *, english=None, subqueries=()):
        return AdvancedEvidence(self.items, question, False, False, ())


def _web_service(understander, flow, search) -> AdvancedTurnService:
    return AdvancedTurnService(
        cast(Any, Threads()),
        cast(Any, flow),
        cast(Any, WebComposer()),
        understander=cast(Any, understander),
        web=_web(search),
    )


async def test_a_normal_turn_announces_each_step_in_order() -> None:
    events = await _run(AdvancedTurnService(Threads(), Flow(), Composer()))

    assert _trail(events) == [
        ("understand", "done"),
        ("retrieve", "started"),
        ("retrieve", "done"),
        ("compose", "started"),
        ("verify", "done"),
    ]
    types = [event.type for event in events]
    assert types[0] == EVENT_STARTED and types[-1] == EVENT_COMPLETED
    assert types.index(EVENT_STEP) == 1
    assert types.index(EVENT_EVIDENCE) < types.index(EVENT_TOKEN)
    # A step keeps its number from started to done, so a client updates one row.
    assert [step["step"] for step in _steps(events)] == [1, 2, 2, 3, 4]


async def test_retrieve_counts_the_evidence_and_every_step_has_its_fixed_label() -> None:
    steps = _steps(await _run(AdvancedTurnService(Threads(), Flow(), Composer())))

    done = next(s for s in steps if s["tool"] == "retrieve" and s["status"] == "done")
    assert done["count"] == 1
    assert all(step["message"] == ADVANCED_STEP_LABELS[step["tool"]] for step in steps)
    assert "elapsed_ms" in steps[0]


async def test_a_widened_search_adds_a_corrective_step() -> None:
    events = await _run(AdvancedTurnService(Threads(), _ExpandedFlow(), Composer()))

    assert ("corrective", "done") in _trail(events)


async def test_step_payloads_carry_no_question_snippet_or_title() -> None:
    steps = _steps(await _run(AdvancedTurnService(Threads(), Flow(), Composer())))

    allowed = {"step", "tool", "status", "message", "count", "elapsed_ms"}
    assert all(set(step) <= allowed for step in steps)
    serialized = json.dumps(steps, ensure_ascii=False)
    assert "CANARY" not in serialized and "Fact." not in serialized


async def test_the_web_step_reports_its_sources() -> None:
    understander = Understander(QuestionType.META_CURRENT, WebNeed.REQUIRED)
    service = _web_service(understander, Flow(abstain=True), Search([_hit(1), _hit(2)]))

    events = await _run(service)

    assert ("web", "started") in _trail(events)
    done = next(s for s in _steps(events) if s["tool"] == "web" and s["status"] == "done")
    assert done["count"] == 2


async def test_a_web_search_that_is_not_needed_is_skipped() -> None:
    understander = Understander(QuestionType.OUT_OF_CORPUS, WebNeed.MAYBE)
    service = _web_service(understander, Flow(), Search([_hit(1)], delay=0.5))

    events = await _run(service)

    assert ("web", "skipped") in _trail(events)


async def test_a_turn_without_web_has_no_web_step() -> None:
    events = await _run(AdvancedTurnService(Threads(), Flow(), Composer()))

    assert "web" not in [tool for tool, _ in _trail(events)]


async def test_the_companion_lane_emits_no_steps() -> None:
    class CompanionUnderstander:
        async def understand(self, message, previous, budget=None):
            return Understanding(Lane.COMPANION, message)

    class CompanionComposer(Composer):
        async def compose_companion(self, question, **context):
            return ComposedAnswer("Chào Senpai.", False, status="companion")

    service = AdvancedTurnService(
        cast(Any, Threads()),
        cast(Any, Flow()),
        cast(Any, CompanionComposer()),
        understander=cast(Any, CompanionUnderstander()),
    )

    events = await _run(service)

    assert _steps(events) == []
    assert events[-1].type == EVENT_COMPLETED


async def test_token_deltas_still_join_to_the_response() -> None:
    events = await _run(AdvancedTurnService(Threads(), Flow(), Composer()))

    joined = "".join(e.data["delta"] for e in events if e.type == EVENT_TOKEN)

    assert joined.replace(" ", "") == events[-1].data["response"].replace(" ", "")


async def test_evidence_events_carry_title_url_and_tier_but_no_text() -> None:
    wiki = _lore("https://w/Yinlin", "Yinlin")
    structured = _lore("Yinlin", None, collection="kb_entities")
    service = AdvancedTurnService(Threads(), _LoreFlow(wiki, structured), Composer())

    events = await _run(service)

    shown = [e.data for e in events if e.type == EVENT_EVIDENCE]
    assert (shown[0]["title"], shown[0]["url"], shown[0]["tier"]) == (
        "Yinlin",
        "https://w/Yinlin",
        "canon",
    )
    assert (shown[1]["title"], shown[1]["url"], shown[1]["tier"]) == (
        EVIDENCE_UNTITLED,
        None,
        "structured",
    )
    assert "SNIPPET-CANARY" not in json.dumps(shown)


async def test_memory_and_web_evidence_are_never_announced() -> None:
    private = EVIDENCE.model_copy(update={"kind": "memory"})
    web = EVIDENCE.model_copy(update={"kind": "web", "evidence_id": "web:1"})
    service = AdvancedTurnService(Threads(), _LoreFlow(private, web), Composer())

    events = await _run(service)

    assert EVENT_EVIDENCE not in [event.type for event in events]
