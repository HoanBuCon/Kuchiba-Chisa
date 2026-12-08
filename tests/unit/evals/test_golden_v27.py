"""Golden v2.7 composition: pairs, split discipline and the process-only schema (ADR-0009)."""

from collections import Counter
from pathlib import Path

import pytest
from pydantic import ValidationError

from evals.dataset import (
    Behavior,
    Category,
    GoldenCase,
    GoldenSet,
    Split,
    Tier,
    WebExpectation,
    load_golden_set,
)
from evals.scoring import CaseResult, Status, summarize

GOLDEN_V2 = Path("data/evaluations/golden_v2/golden_v2.yaml")
V27 = "golden-v2.7"


def _added() -> list[GoldenCase]:
    return [case for case in load_golden_set(GOLDEN_V2).cases if case.introduced_in == V27]


def _base(**overrides: object) -> dict[str, object]:
    case: dict[str, object] = {
        "id": "theory-001",
        "category": "lore_theory",
        "language": "vi",
        "turns": [{"message": "Giả thuyết nào?"}],
        "expected_behavior": "process_only",
        "web": "required",
    }
    return case | overrides


def test_new_cases_cover_the_new_categories_with_a_75_25_split() -> None:
    added = _added()
    by_category = Counter(case.category for case in added)
    holdout = sum(case.split is Split.HOLDOUT for case in added)

    assert by_category == {
        Category.LORE_THEORY: 12,
        Category.CANON_CONTROL: 12,
        Category.STRUCTURED: 9,
        Category.META: 4,
    }
    assert 0.2 <= holdout / len(added) <= 0.3
    # The owner confirmed the new cases on 2026-12-08.
    assert all(case.verified for case in added)


def test_every_theory_case_has_a_canon_control_in_the_same_split() -> None:
    added = _added()
    theories = {case.id: case for case in added if case.category is Category.LORE_THEORY}
    controls = [case for case in added if case.category is Category.CANON_CONTROL]

    for control in controls:
        theory = theories[control.notes.split("Pair of ")[1].split(";")[0].rstrip(".")]
        assert theory.split is control.split
    assert len(controls) == len(theories)


def test_theory_cases_check_process_only() -> None:
    for case in _added():
        if case.category is Category.LORE_THEORY:
            assert case.expected_behavior is Behavior.PROCESS_ONLY
            assert case.web is WebExpectation.REQUIRED and case.require_hedge
            assert Tier.COMMUNITY in case.require_tiers
            assert not case.expected_facts and not case.relevant_pages


def test_canon_control_cases_expect_no_web_and_a_corpus_answer() -> None:
    for case in _added():
        if case.category is Category.CANON_CONTROL:
            assert case.web is WebExpectation.NONE
            assert {Tier.COMMUNITY, Tier.WEB_WIKI, Tier.WEB_OFFICIAL} <= set(case.forbid_tiers)
            assert case.expected_facts and case.relevant_pages


def test_news_cases_never_accept_community_sources() -> None:
    for case in _added():
        if case.category is Category.META:
            assert case.web is WebExpectation.REQUIRED
            assert Tier.COMMUNITY in case.forbid_tiers


def test_new_cases_use_variants_beyond_plain_vietnamese() -> None:
    languages = {case.language.value for case in _added()}

    assert {"en", "vi_no_diacritics", "teencode"} <= languages


def test_holdout_split_of_older_cases_is_untouched() -> None:
    older = [case for case in load_golden_set(GOLDEN_V2).cases if not case.introduced_in]

    assert len(older) == 165
    assert sum(case.split is Split.HOLDOUT for case in older) == 34


def test_process_only_case_cannot_carry_facts_or_pages() -> None:
    with pytest.raises(ValidationError, match="cannot expect facts or pages"):
        GoldenCase.model_validate(_base(expected_facts=[["x"]]))


def test_process_only_case_needs_a_process_check() -> None:
    with pytest.raises(ValidationError, match="need a web, tier or hedge check"):
        GoldenCase.model_validate(_base(web="any"))


def test_no_web_expectation_cannot_require_a_web_tier() -> None:
    with pytest.raises(ValidationError, match="expects no web"):
        GoldenCase.model_validate(_base(web="none", require_tiers=["community"]))


def test_a_tier_cannot_be_required_and_forbidden() -> None:
    with pytest.raises(ValidationError, match="both required and forbidden"):
        GoldenCase.model_validate(_base(require_tiers=["community"], forbid_tiers=["community"]))


def test_process_categories_stay_out_of_the_abstention_metrics() -> None:
    results = [
        CaseResult("theory-001", "lore_theory", Status.SCORED, abstained=True),
        CaseResult("meta-001", "meta", Status.SCORED, abstained=True),
        CaseResult("lore-001", "lore_single_hop", Status.SCORED, abstained=False),
    ]

    summary = summarize(results, set())

    assert summary.abstain_precision is None
    assert summary.false_abstain_rate == 0.0


def test_committed_set_still_loads_as_one_golden_set() -> None:
    golden = load_golden_set(GOLDEN_V2)

    assert isinstance(golden, GoldenSet) and golden.dataset_version == V27
