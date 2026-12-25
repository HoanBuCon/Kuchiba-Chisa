"""Web-usage checks: did the turn search, which tiers it cited, was speculation labelled."""

import pytest

from evals.dataset import Behavior, Category, GoldenCase, Language, Tier, Turn, WebExpectation
from evals.web_usage import check_web, observe_web

TURNS = (Turn(message="Hỏi"),)


def _case(**overrides: object) -> GoldenCase:
    fields: dict[str, object] = {
        "id": "theory-001",
        "category": Category.LORE_THEORY,
        "language": Language.VI,
        "turns": TURNS,
        "expected_behavior": Behavior.PROCESS_ONLY,
        "web": WebExpectation.REQUIRED,
    }
    return GoldenCase.model_validate(fields | overrides)


def _usage(steps: list[tuple[str, str]], *tiers: str):
    usage = observe_web(tuple(steps), [{"tier": tier} for tier in tiers])
    assert usage is not None
    return usage


def test_a_target_without_step_events_says_nothing_about_web_use() -> None:
    assert observe_web(None, []) is None


def test_attempt_and_return_come_from_the_web_step_statuses() -> None:
    searched = _usage([("retrieve", "done"), ("web", "started"), ("web", "done")])
    empty = _usage([("web", "started"), ("web", "skipped")])
    absent = _usage([("retrieve", "done")])

    assert (searched.attempted, searched.returned) == (True, True)
    assert (empty.attempted, empty.returned) == (True, False)
    assert (absent.attempted, absent.returned) == (False, False)


def test_agentic_web_tool_counts_as_an_attempt() -> None:
    assert _usage([("web_search", "running")]).attempted


def test_required_web_fails_when_the_turn_never_searched() -> None:
    case = _case()

    assert check_web(case, _usage([("retrieve", "done")], "canon"), abstained=False) is False
    assert check_web(case, _usage([("web", "started")], "canon"), abstained=False) is True


def test_required_tiers_need_one_cited_tier_when_the_turn_answered() -> None:
    case = _case(require_tiers=[Tier.COMMUNITY, Tier.WEB_WIKI])
    searched = [("web", "done")]

    assert check_web(case, _usage(searched, "canon", "community"), abstained=False) is True
    assert check_web(case, _usage(searched, "canon"), abstained=False) is False
    assert check_web(case, _usage(searched, "canon"), abstained=True) is True


def test_forbidden_tier_fails_even_when_web_was_expected() -> None:
    case = _case(
        category=Category.META, require_tiers=[Tier.WEB_OFFICIAL], forbid_tiers=[Tier.COMMUNITY]
    )
    steps = [("web", "done")]

    assert check_web(case, _usage(steps, "web_official"), abstained=False) is True
    assert check_web(case, _usage(steps, "web_official", "community"), abstained=False) is False


def test_no_web_expectation_fails_only_when_a_web_source_reaches_the_answer() -> None:
    control = _case(
        category=Category.CANON_CONTROL,
        expected_behavior=Behavior.ANSWER,
        expected_facts=[["x"]],
        web=WebExpectation.NONE,
    )

    assert check_web(control, _usage([("retrieve", "done")], "canon"), abstained=False) is True
    # A lookup that left no source is a cost (canon_web_calls_per_turn), not a failure.
    assert check_web(control, _usage([("web", "skipped")], "canon"), abstained=False) is True
    assert check_web(control, _usage([("web", "done")], "canon"), abstained=False) is True
    assert check_web(control, _usage([], "canon", "community"), abstained=False) is False
    leaked = _usage([("web", "done")], "canon", "web_wiki")
    assert check_web(control, leaked, abstained=False) is False


def test_a_case_without_a_web_expectation_is_not_checked() -> None:
    plain = _case(
        category=Category.LORE_SINGLE_HOP,
        expected_behavior=Behavior.ANSWER,
        expected_facts=[["x"]],
        web=WebExpectation.ANY,
    )

    assert check_web(plain, _usage([("web", "done")], "community"), abstained=False) is None


def test_canon_web_calls_per_turn_counts_only_canon_control_turns() -> None:
    from evals.scoring import CaseResult, Status, summarize

    def result(case_id: str, category: str, attempted: bool) -> CaseResult:
        return CaseResult(case_id, category, Status.SCORED, web_attempted=attempted)

    summary = summarize(
        [
            result("ctrl-001", "canon_control", True),
            result("ctrl-002", "canon_control", False),
            result("theory-001", "lore_theory", True),
        ],
        set(),
    )

    assert summary.canon_web_calls_per_turn == 0.5
    assert summary.web_attempt_rate == 2 / 3
