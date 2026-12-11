"""The committed Agentic set: schema, split, and the shapes the exit gate needs (AGT-008)."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from app.domain.interfaces.agent_runtime import PLANNER_STEP, STATUS_RUNNING
from evals.__main__ import main
from evals.agentic.cost import JUDGE_OUTPUT_TOKENS
from evals.agentic.metrics import PLANNER_STEP as METRICS_PLANNER_STEP
from evals.agentic.metrics import STATUS_RUNNING as METRICS_STATUS_RUNNING
from evals.dataset import (
    Behavior,
    Category,
    GoldenCase,
    Mode,
    Split,
    WebExpectation,
    load_golden_set,
)
from evals.gates import QUAL_007_CATEGORIES
from evals.judge import MAX_TOKENS

AGENTIC_V1 = Path("data/evaluations/agentic_v1/agentic_v1.yaml")


@pytest.fixture(scope="module")
def cases() -> tuple[GoldenCase, ...]:
    return load_golden_set(AGENTIC_V1).cases


def test_set_has_the_agreed_size_and_both_splits(cases) -> None:
    assert 20 <= len(cases) <= 30
    assert {case.split for case in cases} == {Split.DEV, Split.HOLDOUT}


def test_every_case_is_an_unverified_single_turn_agentic_case(cases) -> None:
    assert all(case.mode is Mode.AGENTIC and not case.verified for case in cases)
    assert all(len(case.turns) == 1 for case in cases)


def test_set_covers_the_qual_007_group_ask_user_and_web_free_lore(cases) -> None:
    by_category = {case.category.value for case in cases}

    assert by_category >= QUAL_007_CATEGORIES
    assert sum(case.expected_behavior is Behavior.ASK_USER for case in cases) >= 3
    assert sum(case.web is WebExpectation.NONE for case in cases) >= 3
    assert all(
        case.category is Category.ASK_BACK
        for case in cases
        if case.expected_behavior is Behavior.ASK_USER
    )


def test_ask_user_case_cannot_expect_facts() -> None:
    with pytest.raises(ValidationError):
        GoldenCase.model_validate(
            {
                "id": "ask-001",
                "category": "ask_back",
                "language": "vi",
                "turns": [{"message": "Ở đâu?"}],
                "expected_behavior": "ask_user",
                "expected_facts": [["a"]],
            }
        )


def test_validate_command_shows_the_agentic_set(capsys) -> None:
    assert main(["validate"]) == 0

    output = capsys.readouterr().out
    assert "golden-v2.7" in output
    assert "agentic-v1: 28 cases, 28 unverified" in output


def test_mirrored_constants_match_their_sources() -> None:
    assert (METRICS_PLANNER_STEP, METRICS_STATUS_RUNNING) == (PLANNER_STEP, STATUS_RUNNING)
    assert JUDGE_OUTPUT_TOKENS == MAX_TOKENS
