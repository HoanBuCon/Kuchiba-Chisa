"""Golden set schema rejects malformed cases and the committed golden v2 stays valid."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from evals.dataset import Behavior, Category, GoldenCase, Split, load_golden_set
from evals.scoring import Observation, detect_abstain

GOLDEN_V2 = Path("data/evaluations/golden_v2/golden_v2.yaml")


def _case(**overrides: object) -> dict[str, object]:
    case: dict[str, object] = {
        "id": "lore-001",
        "category": "lore_single_hop",
        "language": "vi",
        "turns": [{"message": "Chisa thuộc hệ gì?"}],
        "expected_facts": [["havoc"]],
    }
    return case | overrides


def test_answer_case_requires_facts() -> None:
    with pytest.raises(ValidationError, match="need expected_facts"):
        GoldenCase.model_validate(_case(expected_facts=[]))


def test_abstain_case_rejects_facts() -> None:
    with pytest.raises(ValidationError, match="cannot expect facts"):
        GoldenCase.model_validate(_case(expected_behavior="abstain"))


def test_fact_needs_a_surface_form() -> None:
    with pytest.raises(ValidationError, match="at least one surface form"):
        GoldenCase.model_validate(_case(expected_facts=[[]]))


def test_sessions_is_the_highest_turn_session() -> None:
    case = GoldenCase.model_validate(
        _case(turns=[{"session": 1, "message": "a"}, {"session": 2, "message": "b"}])
    )
    assert case.sessions == 2


def test_committed_golden_v2_is_valid_and_covers_every_category() -> None:
    golden = load_golden_set(GOLDEN_V2)
    # Ask-back questions belong to the Agentic set, not to the golden set.
    assert {case.category for case in golden.cases} == set(Category) - {Category.ASK_BACK}
    assert len(golden.cases) >= 30


def test_split_defaults_to_dev_and_rejects_unknown_values() -> None:
    assert GoldenCase.model_validate(_case()).split is Split.DEV
    assert GoldenCase.model_validate(_case(split="holdout")).split is Split.HOLDOUT
    with pytest.raises(ValidationError):
        GoldenCase.model_validate(_case(split="test"))


def test_committed_holdout_is_owner_confirmed_and_has_lore_follow_ups() -> None:
    golden = load_golden_set(GOLDEN_V2)
    holdout = [case for case in golden.cases if case.split is Split.HOLDOUT]

    assert len(holdout) >= 30
    assert any(len(case.turns) > 1 and case.relevant_pages for case in holdout)
    # Cases added after the owner's confirmation stay unverified until the next confirmation.
    assert all(case.verified for case in holdout if not case.introduced_in)


def test_out_of_scope_cases_cover_only_unanswerable_lore_and_real_time_data() -> None:
    golden = load_golden_set(GOLDEN_V2)
    out_of_scope = [c for c in golden.cases if c.id.startswith("oos-4")]

    assert golden.dataset_version == "golden-v2.7"
    # Banner questions moved to a web answer in golden-v2.7 (ADV-013); the rest stay abstentions.
    web = {"oos-415", "oos-416"}
    assert len(out_of_scope) == 11
    assert all(c.expected_behavior is Behavior.PROCESS_ONLY for c in out_of_scope if c.id in web)
    assert all(
        c.expected_behavior is Behavior.ABSTAIN for c in out_of_scope if c.id not in web
    )


def test_real_time_data_decline_counts_as_abstention() -> None:
    golden = load_golden_set(GOLDEN_V2)
    answer = Observation("Em không có dữ liệu thời gian thực nên không dám nói con số, Senpai.")

    assert detect_abstain(answer, golden.abstain_markers)
