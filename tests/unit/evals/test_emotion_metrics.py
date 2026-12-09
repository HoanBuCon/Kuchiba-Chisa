"""Agreement statistics of the emotion label suite, checked against hand-worked values."""

import pytest

from evals.emotion import metrics


def test_kappa_is_one_for_perfect_agreement_and_zero_for_chance() -> None:
    gold = ["a", "a", "b", "b"]

    assert metrics.cohen_kappa(gold, gold) == 1.0
    assert metrics.cohen_kappa(gold, ["a", "b", "a", "b"]) == pytest.approx(0.0)


def test_kappa_matches_a_hand_worked_table() -> None:
    gold = ["y"] * 25 + ["y"] * 25 + ["n"] * 10 + ["n"] * 40
    predicted = ["y"] * 25 + ["n"] * 25 + ["y"] * 10 + ["n"] * 40

    assert metrics.cohen_kappa(gold, predicted) == pytest.approx(0.3)


def test_kappa_is_none_without_data_or_with_one_label_only() -> None:
    assert metrics.cohen_kappa([], []) is None
    assert metrics.cohen_kappa(["a", "a"], ["a", "a"]) is None


def test_macro_f1_ignores_labels_missing_from_the_gold_set() -> None:
    gold = ["a", "a", "b", "b"]
    predicted = ["a", "b", "b", "b"]

    # a: precision 1, recall 0.5 -> 2/3; b: precision 2/3, recall 1 -> 0.8
    assert metrics.macro_f1(gold, predicted, ["a", "b", "unused"]) == pytest.approx(
        (2 / 3 + 0.8) / 2
    )


def test_recall_and_false_alarm_rate() -> None:
    gold = ["rude", "rude", "tease", "chitchat", "chitchat"]
    predicted = ["rude", "tease", "rude", "chitchat", "chitchat"]

    assert metrics.recall(gold, predicted, "rude") == 0.5
    assert metrics.false_alarm_rate(gold, predicted, "rude") == pytest.approx(1 / 3)
    assert metrics.recall(gold, predicted, "boundary_push") is None


def test_weighted_kappa_punishes_a_far_miss_more_than_a_near_miss() -> None:
    order = ["low", "medium", "high"]
    gold = ["low", "medium", "high", "low", "high", "medium"]
    near = ["low", "high", "high", "medium", "high", "medium"]
    far = ["low", "medium", "low", "low", "high", "high"]

    assert metrics.weighted_kappa(gold, gold, order) == 1.0
    assert metrics.weighted_kappa(gold, near, order) > metrics.weighted_kappa(gold, far, order)


def test_fleiss_kappa_is_one_when_every_repeat_agrees() -> None:
    assert metrics.fleiss_kappa([["a"] * 3, ["b"] * 3, ["a"] * 3]) == 1.0


def test_fleiss_kappa_drops_when_repeats_disagree() -> None:
    steady = metrics.fleiss_kappa(
        [["a", "a", "a"], ["b", "b", "b"], ["a", "a", "a"], ["b", "b", "b"]]
    )
    noisy = metrics.fleiss_kappa(
        [["a", "b", "a"], ["b", "b", "a"], ["a", "a", "b"], ["b", "a", "b"]]
    )

    assert noisy < steady


def test_fleiss_kappa_needs_the_same_number_of_repeats_for_every_item() -> None:
    assert metrics.fleiss_kappa([["a", "a"], ["b"]]) is None
    assert metrics.fleiss_kappa([]) is None


def test_confusion_counts_by_gold_then_predicted() -> None:
    table = metrics.confusion(["a", "a", "b"], ["a", "b", "b"])

    assert table == {"a": {"a": 1, "b": 1}, "b": {"b": 1}}
