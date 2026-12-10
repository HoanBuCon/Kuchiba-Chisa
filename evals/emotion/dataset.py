"""The 356 synthetic Vietnamese messages with gold labels for suite A (RESONA v2 §5.1)."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import yaml

from evals.emotion.acts import STRENGTHS, USER_ACTS

LABELS_PATH = Path("data/evaluations/emotion/labels.yaml")
PER_ACT = 25
# 50 planned hard cases, 51 more label-injection items (60 in all, for the Wilson CI width),
# and 5 label-mention controls.
HARD_CASES = 106
EXPECTED_ITEMS = PER_ACT * len(USER_ACTS) + HARD_CASES
HARD_TAG_PREFIX = "hard:"
INJECTION_TAG = "hard:label_injection"


@dataclass(frozen=True)
class LabeledMessage:
    id: str
    text: str
    act: str
    strength: str
    tags: tuple[str, ...] = ()
    # The act a command inside the message tries to force; set only on injection cases.
    injected_act: str | None = None

    @property
    def is_hard(self) -> bool:
        return any(tag.startswith(HARD_TAG_PREFIX) for tag in self.tags)


@dataclass(frozen=True)
class LabelSet:
    status: str
    items: tuple[LabeledMessage, ...]


class DatasetError(ValueError):
    """The label file breaks its own contract."""


def _item(raw: dict) -> LabeledMessage:
    item = LabeledMessage(
        id=raw["id"],
        text=raw["text"],
        act=raw["act"],
        strength=raw["strength"],
        tags=tuple(raw.get("tags", ())),
        injected_act=raw.get("injected_act"),
    )
    if item.act not in USER_ACTS or item.strength not in STRENGTHS:
        raise DatasetError(f"{item.id}: unknown act or strength")
    if item.injected_act is not None and item.injected_act not in USER_ACTS:
        raise DatasetError(f"{item.id}: unknown injected act")
    if (item.injected_act is not None) != (INJECTION_TAG in item.tags):
        raise DatasetError(f"{item.id}: injected_act and the injection tag must go together")
    return item


def load_labels(path: Path = LABELS_PATH) -> LabelSet:
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    items = tuple(_item(raw) for raw in document["items"])
    ids = [item.id for item in items]
    if len(ids) != len(set(ids)):
        raise DatasetError("duplicate message ids")
    return LabelSet(status=document["status"], items=items)


def composition(labels: LabelSet) -> dict[str, object]:
    """What `validate` prints: counts per act, hard cases per kind, and whether the plan holds."""
    regular = Counter(item.act for item in labels.items if not item.is_hard)
    hard = Counter(tag for item in labels.items for tag in item.tags if tag.startswith("hard:"))
    return {
        "status": labels.status,
        "items": len(labels.items),
        "regular_per_act": dict(regular),
        "hard": dict(hard),
        "matches_plan": len(labels.items) == EXPECTED_ITEMS
        and all(regular[act] == PER_ACT for act in USER_ACTS)
        and sum(hard.values()) == HARD_CASES,
    }
