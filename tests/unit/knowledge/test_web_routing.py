"""ADV-013: golden v2.7 web routing, replayed from the structured understanding of each case."""

from __future__ import annotations

from typing import Any, cast

import pytest

from app.domain.services.knowledge.understanding import QuestionType, WebNeed
from app.domain.services.knowledge.web_context import (
    DEGRADED_WEB_TIMEOUT,
    WebContext,
    WebSettings,
)
from tests.unit.knowledge.test_advanced_web import (
    ALLOWED,
    Search,
    Understander,
    _hit,
    _run,
    _service,
    _web,
)

WEB_STEP = "web"


def _web_statuses(events) -> list[str]:
    steps = [e.data for e in events if e.type == "agent.step"]
    return [step["status"] for step in steps if step["tool"] == WEB_STEP]


def _patient_web(search, *, timeout: float, patient: float) -> WebContext:
    settings = WebSettings(ALLOWED, timeout_seconds=timeout, patient_timeout_seconds=patient)
    return WebContext(cast(Any, search), settings)


# ctrl-002, ctrl-006, ctrl-010, ctrl-012: canon questions whose plan only said "maybe".
@pytest.mark.parametrize(
    "message",
    [
        "Who is second-in-command of the Black Shores after Rover?",
        "Which nation is the Dark Tide native to?",
        "Black Shores được xây trên loại quặng nào?",
        "Leviathan tự cho mình là gì ở Rinascita?",
    ],
)
async def test_a_canon_question_with_a_maybe_need_and_a_strong_corpus_never_starts_a_search(
    message: str,
) -> None:
    search = Search([_hit(1)])
    service, composer = _service(
        Understander(QuestionType.LORE_CANON, WebNeed.MAYBE, "Black Shores"), _web(search)
    )

    events = await _run(service, message)

    assert search.calls == []
    assert _web_statuses(events) == []
    assert composer.calls[0][2].get("web", ()) == ()


async def test_a_deferred_maybe_need_searches_after_retrieval_when_the_corpus_is_weak() -> None:
    search = Search([_hit(1)])
    service, composer = _service(
        Understander(QuestionType.LORE_CANON, WebNeed.MAYBE), _web(search), abstain=True
    )

    events = await _run(service)

    assert len(search.calls) == 1
    assert _web_statuses(events) == ["started", "done"]
    assert len(composer.calls[0][2]["web"]) == 1


async def test_a_deferred_search_waits_for_retrieval_so_the_step_follows_it() -> None:
    service, _ = _service(
        Understander(QuestionType.LORE_CANON, WebNeed.MAYBE), _web(Search([_hit(1)])), abstain=True
    )

    events = await _run(service)

    tools = [e.data["tool"] for e in events if e.type == "agent.step"]
    first_retrieve_done = next(
        i
        for i, e in enumerate(events)
        if e.type == "agent.step" and e.data["tool"] == "retrieve" and e.data["status"] == "done"
    )
    web_started = next(
        i
        for i, e in enumerate(events)
        if e.type == "agent.step" and e.data["tool"] == WEB_STEP and e.data["status"] == "started"
    )
    assert "retrieve" in tools
    assert web_started > first_retrieve_done


async def test_a_required_need_on_a_canon_question_still_searches_beside_retrieval() -> None:
    search = Search([_hit(1)])
    service, _ = _service(Understander(QuestionType.LORE_CANON, WebNeed.REQUIRED), _web(search))

    events = await _run(service)

    assert len(search.calls) == 1
    assert _web_statuses(events)[0] == "started"


async def test_a_maybe_need_outside_canon_still_searches_beside_retrieval() -> None:
    search = Search([_hit(1)])
    service, _ = _service(Understander(QuestionType.OUT_OF_CORPUS, WebNeed.MAYBE), _web(search))

    events = await _run(service)

    assert len(search.calls) == 1
    assert _web_statuses(events)[0] == "started"


# theory-004, theory-005, theory-006: the search ran past 2.5 s and was cut off.
@pytest.mark.parametrize("need", [WebNeed.NONE, WebNeed.MAYBE])
async def test_a_theory_search_outlasts_the_base_timeout_and_reaches_the_answer(
    need: WebNeed,
) -> None:
    search = Search([_hit(1), _hit(2)], delay=0.2)
    service, composer = _service(
        Understander(QuestionType.LORE_THEORY, need, "Tacet Field origin"),
        _patient_web(search, timeout=0.05, patient=1.0),
    )

    events = await _run(service, "cong dong co gia thuyet gi ve nguon goc cua Tacet Field vay")

    assert len(composer.calls[0][2]["web"]) == 2
    assert _web_statuses(events) == ["started", "done"]
    assert service._threads.turns[0].degraded.count(DEGRADED_WEB_TIMEOUT) == 0


# meta-003: a news question whose search was cut off.
async def test_a_required_news_search_outlasts_the_base_timeout() -> None:
    search = Search([_hit(1)], delay=0.2)
    service, composer = _service(
        Understander(
            QuestionType.META_CURRENT, WebNeed.REQUIRED, "Wuthering Waves upcoming events"
        ),
        _patient_web(search, timeout=0.05, patient=1.0),
    )

    await _run(service, "wuwa sap toi co su kien gi dang chu y khong")

    assert len(composer.calls[0][2]["web"]) == 1


async def test_a_search_beyond_the_patient_timeout_still_degrades_the_turn() -> None:
    service, composer = _service(
        Understander(QuestionType.LORE_THEORY, WebNeed.NONE),
        _patient_web(Search([_hit(1)], delay=1.0), timeout=0.02, patient=0.05),
    )

    events = await _run(service)

    assert events[-1].type == "turn.completed"
    assert DEGRADED_WEB_TIMEOUT in service._threads.turns[0].degraded
    assert composer.calls[0][2]["web"] == ()


async def test_a_deferred_search_keeps_the_base_timeout() -> None:
    search = Search([_hit(1)], delay=0.2)
    service, composer = _service(
        Understander(QuestionType.LORE_CANON, WebNeed.MAYBE),
        _patient_web(search, timeout=0.05, patient=1.0),
        abstain=True,
    )

    await _run(service)

    assert composer.calls[0][2]["web"] == ()
    assert DEGRADED_WEB_TIMEOUT in service._threads.turns[0].degraded


async def test_find_uses_the_longer_of_the_two_timeouts_only_when_patient() -> None:
    web = _patient_web(Search([_hit(1)], delay=0.2), timeout=0.05, patient=1.0)

    assert (await web.find("version")).timed_out
    assert (await web.find("version", patient=True)).sources
