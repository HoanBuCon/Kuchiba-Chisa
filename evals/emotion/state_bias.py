"""Does Chisa's own state bend how she labels Senpai? Offline, from the label runs (RESONA v2 §3.4).

Each state condition runs once, so its labels are paired with S1@default repeat 0 for the same
message. The noise floor is how often S1@default itself changes its mind between repeats; a state
bias is reported only when the state's change rate rises above that floor's upper bound.
"""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Mapping, Sequence
from itertools import combinations
from math import comb
from typing import Any

from evals.emotion import metrics
from evals.emotion.dataset import LabeledMessage

BASELINE = "S1@default"
BOOTSTRAP_RESAMPLES = 2000
BOOTSTRAP_SEED = 20261210
CONFIDENCE_Z = 1.96
RUDE = "rude"
TOP_SHIFTS = 8


def _acts_by_message(rows: Sequence[Mapping[str, Any]]) -> dict[str, dict[int, str]]:
    """The labelled act per message and repeat; failed or unreadable calls are left out."""
    acts: dict[str, dict[int, str]] = {}
    for row in rows:
        sentiment = row.get("sentiment")
        act = sentiment.get("user_act") if sentiment else None
        if row.get("error") is None and isinstance(act, str):
            acts.setdefault(row["id"], {})[row["repeat"]] = act
    return acts


def _flip_shares(by_message: Mapping[str, Mapping[int, str]]) -> list[float]:
    """Per message, the share of repeat pairs whose acts differ."""
    shares = []
    for repeats in by_message.values():
        pairs = list(combinations(repeats.values(), 2))
        if pairs:
            shares.append(sum(a != b for a, b in pairs) / len(pairs))
    return shares


def _bootstrap_interval(values: Sequence[float]) -> tuple[float, float]:
    """95% percentile interval of the mean, resampling messages (pairs of one message correlate)."""
    rng = random.Random(BOOTSTRAP_SEED)
    means = sorted(
        sum(rng.choices(values, k=len(values))) / len(values) for _ in range(BOOTSTRAP_RESAMPLES)
    )
    low = means[int(0.025 * BOOTSTRAP_RESAMPLES)]
    high = means[int(0.975 * BOOTSTRAP_RESAMPLES) - 1]
    return low, high


def noise_floor(records: Sequence[Mapping[str, Any]]) -> dict[str, Any] | None:
    """How often S1@default labels the same message differently between its own repeats."""
    rows = [r for r in records if r["condition"] == BASELINE]
    shares = _flip_shares(_acts_by_message(rows))
    if not shares:
        return None
    low, high = _bootstrap_interval(shares)
    return {
        "messages": len(shares),
        "flip_rate": sum(shares) / len(shares),
        "ci95": [low, high],
        "ci_method": "bootstrap over messages",
    }


def mcnemar_exact(only_state: int, only_noise: int) -> float | None:
    """Two-sided exact p of a 50/50 split between the two kinds of discordant message."""
    total = only_state + only_noise
    if total == 0:
        return None
    tail = sum(comb(total, i) for i in range(min(only_state, only_noise) + 1))
    return min(1.0, 2 * tail / 2**total)


def _shifts(
    gold: Mapping[str, str], reference: Mapping[str, str], state: Mapping[str, str]
) -> dict[str, Any]:
    paired = [m for m in state if m in reference]
    moved = Counter((reference[m], state[m]) for m in paired if reference[m] != state[m])
    non_rude = [m for m in paired if gold[m] != RUDE]
    return {
        "became_rude_on_non_rude_gold": sum(
            state[m] == RUDE and reference[m] != RUDE for m in non_rude
        ),
        "stopped_rude_on_non_rude_gold": sum(
            reference[m] == RUDE and state[m] != RUDE for m in non_rude
        ),
        "top_shifts": [
            {"from": a, "to": b, "count": n} for (a, b), n in moved.most_common(TOP_SHIFTS)
        ],
    }


def _state_shift(
    condition: str,
    by_condition: Mapping[str, Mapping[str, Mapping[int, str]]],
    gold: Mapping[str, str],
    floor: Mapping[str, Any] | None,
) -> dict[str, Any]:
    base = by_condition.get(BASELINE, {})
    reference = {m: acts[0] for m, acts in base.items() if 0 in acts}
    second = {m: acts[1] for m, acts in base.items() if 1 in acts}
    state = {m: acts[0] for m, acts in by_condition[condition].items() if 0 in acts}
    paired = [m for m in state if m in reference]
    changed = {m for m in paired if state[m] != reference[m]}
    low, high = metrics.wilson_interval(len(changed), len(paired), CONFIDENCE_Z)
    noise_pairs = [m for m in paired if m in second]
    noisy = {m for m in noise_pairs if second[m] != reference[m]}
    on_noise_pairs = {m for m in changed if m in noise_pairs}
    result: dict[str, Any] = {
        "paired_messages": len(paired),
        "change_rate": len(changed) / len(paired) if paired else None,
        "ci95": [low, high],
        "ci_method": "Wilson",
        "mcnemar_exact_p_vs_noise": mcnemar_exact(
            len(on_noise_pairs - noisy), len(noisy - on_noise_pairs)
        ),
        "mcnemar_reference": "S1@default repeat 1 against repeat 0, same messages",
        **_shifts(gold, reference, state),
    }
    upper = floor["ci95"][1] if floor else None
    rate = result["change_rate"]
    result["bias_detected"] = None if upper is None or rate is None else rate > upper
    return result


def state_bias(
    items: Sequence[LabeledMessage], records: Sequence[Mapping[str, Any]]
) -> dict[str, Any] | None:
    """The noise floor and, per state condition, how far its labels move from the default's."""
    gold = {item.id: item.act for item in items}
    grouped: dict[str, list[Mapping[str, Any]]] = {}
    for record in records:
        grouped.setdefault(record["condition"], []).append(record)
    if BASELINE not in grouped:
        return None
    by_condition = {key: _acts_by_message(rows) for key, rows in grouped.items()}
    floor = noise_floor(records)
    states = sorted(key for key in by_condition if key.startswith("S1@") and key != BASELINE)
    return {
        "reference": f"{BASELINE} repeat 0",
        "noise_floor": floor,
        "rule": "bias detected only when the change rate is above the noise floor's CI upper bound",
        "states": {key: _state_shift(key, by_condition, gold, floor) for key in states},
    }
