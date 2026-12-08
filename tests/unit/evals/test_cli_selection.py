"""`python -m evals run` case selection: category, split, limit and the owner-confirmed filter."""

from pathlib import Path

from evals.__main__ import _parser, select_cases
from evals.dataset import load_golden_set

GOLDEN_V2 = Path("data/evaluations/golden_v2/golden_v2.yaml")


def _select(*flags: str):
    args = _parser().parse_args(["run", "--base-url", "http://x", *flags])
    return select_cases(load_golden_set(GOLDEN_V2), args)


def test_new_categories_can_be_selected_by_name() -> None:
    cases = _select("--category", "lore_theory", "--split", "holdout")

    assert [case.id for case in cases] == ["theory-010", "theory-011", "theory-012"]


def test_baseline_only_reproduces_the_v26_case_list() -> None:
    cases = _select("--baseline-only")

    assert len(cases) == 165
    assert not any(case.introduced_in for case in cases)


def test_every_case_runs_without_the_filter() -> None:
    assert len(_select()) == 202
    assert len(_select("--limit", "5")) == 5
