"""Scoring of web and citation behaviour on recorded v2 turn payloads; no network, no model."""

import json
from pathlib import Path

import httpx
import pytest

from evals.dataset import GoldenCase, load_golden_set
from evals.scoring import Status, score_case
from evals.targets import HttpChatV2Target, Observation

FIXTURES = Path(__file__).parent / "fixtures" / "v2_turns"
GOLDEN_V2 = Path("data/evaluations/golden_v2/golden_v2.yaml")


def _case(case_id: str) -> GoldenCase:
    return next(case for case in load_golden_set(GOLDEN_V2).cases if case.id == case_id)


async def _observe(fixture: str, case: GoldenCase) -> Observation:
    events = json.loads((FIXTURES / f"{fixture}.json").read_text(encoding="utf-8"))["events"]
    body = "".join(f"event: {name}\ndata: {json.dumps(data)}\n\n" for name, data in events)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("anonymous-session"):
            return httpx.Response(200, json={"access_token": "t"})
        return httpx.Response(200, text=body)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://test")
    async with client:
        return await HttpChatV2Target(client).answer(case)


async def _score(fixture: str, case_id: str):
    case = _case(case_id)
    return score_case(case, await _observe(fixture, case), ())


async def test_theory_turn_that_searched_and_cited_validly_passes() -> None:
    result = await _score("theory_ok", "theory-001")

    assert result.status is Status.SCORED
    assert (result.web_attempted, result.web_ok, result.citations_ok) == (True, True, True)
    assert result.correct and result.fact_recall is None


async def test_theory_turn_that_cites_a_forum_post_inline_passes() -> None:
    result = await _score("theory_cited_web", "theory-001")

    assert result.citations_ok is True and result.citation_problems == ()
    assert result.correct


async def test_theory_turn_with_markers_out_of_order_fails() -> None:
    result = await _score("theory_bad_numbering", "theory-001")

    assert result.citations_ok is False
    assert "marker_not_contiguous" in result.citation_problems
    assert not result.correct


async def test_theory_turn_without_a_web_search_fails() -> None:
    result = await _score("theory_no_web", "theory-001")

    assert result.web_attempted is False and result.web_ok is False
    assert not result.correct


async def test_canon_control_that_stays_in_the_corpus_passes() -> None:
    result = await _score("control_clean", "ctrl-001")

    assert (result.web_attempted, result.web_ok, result.citations_ok) == (False, True, True)
    assert result.correct and result.fact_recall == 1.0


async def test_canon_control_that_called_the_web_leaks_even_if_the_fact_is_right() -> None:
    result = await _score("control_leak", "ctrl-001")

    assert result.correct and result.fact_recall == 1.0
    assert result.web_attempted is True and result.web_ok is False


async def test_turn_without_v2_citation_fields_is_not_scored_for_citations() -> None:
    result = await _score("legacy_citations", "ctrl-001")

    assert result.citations_ok is None and result.citation_problems == ()


def test_process_only_case_is_skipped_by_a_target_without_step_events() -> None:
    result = score_case(_case("theory-001"), Observation(answer="Giả thuyết."), ())

    assert result.status is Status.SKIPPED
    assert "step events" in result.detail


@pytest.mark.parametrize("case_id", ["theory-001", "meta-001"])
async def test_an_abstained_process_case_is_not_correct(case_id: str) -> None:
    case = _case(case_id)
    observation = await _observe("theory_ok", case)

    abstaining = Observation(
        answer=observation.answer, abstained=True, steps=observation.steps, raw=observation.raw
    )

    assert not score_case(case, abstaining, ()).correct
