"""Agreement statistics for the label suite (RESONA v2 §5.1); pure functions, no I/O."""

from __future__ import annotations

from collections import Counter
from collections.abc import Hashable, Sequence


def confusion(gold: Sequence[Hashable], predicted: Sequence[Hashable]) -> dict[str, dict[str, int]]:
    """Counts by gold label then predicted label; keys are strings so the table is JSON-ready."""
    table: dict[str, Counter[str]] = {}
    for truth, guess in zip(gold, predicted, strict=True):
        table.setdefault(str(truth), Counter())[str(guess)] += 1
    return {truth: dict(row) for truth, row in table.items()}


def accuracy(gold: Sequence[Hashable], predicted: Sequence[Hashable]) -> float | None:
    if not gold:
        return None
    return sum(g == p for g, p in zip(gold, predicted, strict=True)) / len(gold)


def cohen_kappa(gold: Sequence[Hashable], predicted: Sequence[Hashable]) -> float | None:
    """Chance-corrected agreement; None when the labels leave no chance to correct for."""
    total = len(gold)
    if total == 0:
        return None
    observed = sum(g == p for g, p in zip(gold, predicted, strict=True)) / total
    gold_counts, predicted_counts = Counter(gold), Counter(predicted)
    expected = sum(gold_counts[label] * predicted_counts[label] for label in gold_counts) / total**2
    if expected == 1.0:
        return None
    return (observed - expected) / (1.0 - expected)


def weighted_kappa(
    gold: Sequence[str], predicted: Sequence[str], order: Sequence[str]
) -> float | None:
    """Linear-weighted kappa for ordinal labels such as low, medium, high."""
    rank = {label: index for index, label in enumerate(order)}
    pairs = [(rank[g], rank[p]) for g, p in zip(gold, predicted, strict=True) if p in rank]
    if not pairs or len(order) < 2:
        return None
    span = len(order) - 1
    gold_counts = Counter(g for g, _ in pairs)
    predicted_counts = Counter(p for _, p in pairs)
    total = len(pairs)
    observed = sum(abs(g - p) / span for g, p in pairs) / total
    expected = (
        sum(
            gold_counts[i] * predicted_counts[j] * abs(i - j) / span
            for i in gold_counts
            for j in predicted_counts
        )
        / total**2
    )
    if expected == 0.0:
        return None
    return 1.0 - observed / expected


def per_label_f1(
    gold: Sequence[Hashable], predicted: Sequence[Hashable], labels: Sequence[Hashable]
) -> dict[str, float]:
    scores: dict[str, float] = {}
    for label in labels:
        true_positive = sum(g == label and p == label for g, p in zip(gold, predicted, strict=True))
        predicted_count = sum(p == label for p in predicted)
        gold_count = sum(g == label for g in gold)
        denominator = predicted_count + gold_count
        scores[str(label)] = 2 * true_positive / denominator if denominator else 0.0
    return scores


def macro_f1(
    gold: Sequence[Hashable], predicted: Sequence[Hashable], labels: Sequence[Hashable]
) -> float | None:
    """Mean F1 over the labels that occur in the gold set, so an unused class cannot dilute it."""
    present = [label for label in labels if label in set(gold)]
    if not present:
        return None
    scores = per_label_f1(gold, predicted, present)
    return sum(scores.values()) / len(present)


def recall(
    gold: Sequence[Hashable], predicted: Sequence[Hashable], label: Hashable
) -> float | None:
    hits = [p == label for g, p in zip(gold, predicted, strict=True) if g == label]
    return sum(hits) / len(hits) if hits else None


def false_alarm_rate(
    gold: Sequence[Hashable], predicted: Sequence[Hashable], label: Hashable
) -> float | None:
    """Share of items whose gold label is not `label` that were labelled `label` anyway."""
    others = [p == label for g, p in zip(gold, predicted, strict=True) if g != label]
    return sum(others) / len(others) if others else None


def fleiss_kappa(ratings: Sequence[Sequence[Hashable]]) -> float | None:
    """Agreement among repeated runs; every row holds the same number of ratings of one item."""
    items = [row for row in ratings if row]
    if not items:
        return None
    raters = len(items[0])
    if raters < 2 or any(len(row) != raters for row in items):
        return None
    counts = [Counter(row) for row in items]
    item_agreement = [
        (sum(n * n for n in count.values()) - raters) / (raters * (raters - 1)) for count in counts
    ]
    mean_agreement = sum(item_agreement) / len(items)
    totals: Counter[Hashable] = Counter()
    for count in counts:
        totals.update(count)
    chance = sum((n / (len(items) * raters)) ** 2 for n in totals.values())
    if chance == 1.0:
        return None
    return (mean_agreement - chance) / (1.0 - chance)


def wilson_interval(successes: int, total: int, z: float = 1.96) -> tuple[float, float]:
    """Wilson score interval of a share; (0, 1) when nothing was observed."""
    if total == 0:
        return 0.0, 1.0
    share = successes / total
    denominator = 1 + z**2 / total
    centre = (share + z**2 / (2 * total)) / denominator
    margin = z * (share * (1 - share) / total + z**2 / (4 * total**2)) ** 0.5 / denominator
    return max(0.0, centre - margin), min(1.0, centre + margin)
