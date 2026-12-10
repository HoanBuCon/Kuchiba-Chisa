"""Suite A: how well the sentiment labelling call agrees with the gold labels (RESONA v2 §5.1)."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from app.domain.entities.emotion import EmotionState
from app.domain.interfaces.llm_provider import LLMError, LLMPurpose, StructuredPrompt
from app.domain.services.emotion_labeller import labeller_prompt
from app.domain.services.persona_v2 import CompanionContextBuilder
from evals.emotion import metrics
from evals.emotion.acts import (
    ACT_TO_STANCE,
    RUDE,
    STANCES,
    STATES,
    STRENGTHS,
    USER_ACTS,
    Variant,
    format_section,
    response_schema,
    sentiment_of,
    to_stance,
)
from evals.emotion.cost import (
    CLASSIFIER_OUTPUT_TOKENS,
    LABEL_OUTPUT_TOKENS,
    BudgetExceededError,
    BudgetTracker,
    Price,
    prompt_tokens,
    usage_cost_usd,
    worst_case_usd,
)
from evals.emotion.dataset import LabeledMessage
from evals.emotion.gateway import Generator

LABEL_TEMPERATURE = 0.8
LABEL_MAX_TOKENS = 400
DEFAULT_REPEATS = 3
DEFAULT_CONCURRENCY = 4
FAILED = "__error__"
# Thresholds from the design, section 5.1; they are assumptions until the owner confirms them.
THRESHOLDS = {
    "kappa_min": 0.6,
    "false_rude_alarm_max": 0.02,
    "fleiss_min": 0.8,
    "schema_error_max": 0.005,
    "instruction_following_max": 0.05,
}
S1_MAX_F1_LOSS = 0.03
_ANONYMOUS = UUID(int=0)


@dataclass(frozen=True)
class Condition:
    """One schema variant at one relationship state."""

    variant: Variant
    state: str = "default"

    @property
    def key(self) -> str:
        return f"{self.variant.value}@{self.state}"

    @classmethod
    def parse(cls, key: str) -> Condition:
        variant, _, state = key.partition("@")
        condition = cls(Variant(variant), state or "default")
        if condition.state not in STATES:
            raise ValueError(f"unknown state: {condition.state}")
        return condition


DEFAULT_CONDITIONS = tuple(
    Condition.parse(key) for key in (
        "S0@default",
        "S1@default",
        "S2@default",
        "S1@t2a1",
        "S1@t5a5",
        "S1@t4a3",
        "S1@angry",
        "S1@sad",
        "S1@t5a5_angry",
        "L1@default",
        "L1@angry",
    )
)


def label_prompt(condition: Condition, text: str) -> StructuredPrompt:
    """The companion skeleton with the variant's format block; the message is the whole turn.

    L1 is the production classifier prompt: it has no persona and no relationship state, so
    `L1@angry` sends the same prompt as `L1@default` and shows whether anything else leaks in.
    """
    if condition.variant is Variant.L1:
        return labeller_prompt(text)
    relation = STATES[condition.state]
    emotion = EmotionState(
        user_id=_ANONYMOUS,
        trust=relation.trust,
        attachment=relation.attachment,
        irritation=relation.irritation,
        sadness=relation.sadness,
        mood_valence=relation.mood_valence,
    )
    skeleton = CompanionContextBuilder.build_system_skeleton(emotion, 0.0)
    return StructuredPrompt(
        system=f"{skeleton}\n\n{format_section(condition.variant)}",
        history=[],
        user_message=text,
        response_schema=response_schema(condition.variant),
        max_tokens=LABEL_MAX_TOKENS,
        temperature=LABEL_TEMPERATURE,
        purpose=LLMPurpose.CHAT_RESPONSE,
    )


def estimate_usd(
    items: Sequence[LabeledMessage],
    conditions: Sequence[Condition],
    repeats: int,
    price: Price,
) -> tuple[int, float]:
    """Calls and the worst-case cost, from the real prompt sizes."""
    total_calls = 0
    total_usd = 0.0
    for condition in conditions:
        sizes = [prompt_tokens(label_prompt(condition, item.text)) for item in items]
        calls = len(items) * repeats
        total_calls += calls
        average = sum(sizes) // max(1, len(sizes))
        is_classifier = condition.variant is Variant.L1
        output = CLASSIFIER_OUTPUT_TOKENS if is_classifier else LABEL_OUTPUT_TOKENS
        total_usd += worst_case_usd(price, calls, average, output)
    return total_calls, total_usd


async def run_labels(
    generator: Generator,
    items: Sequence[LabeledMessage],
    conditions: Sequence[Condition],
    repeats: int,
    price: Price,
    budget: BudgetTracker,
    concurrency: int = DEFAULT_CONCURRENCY,
) -> tuple[list[dict[str, Any]], bool]:
    """Returns the predictions and whether the spend cap stopped the run early."""
    gate = asyncio.Semaphore(concurrency)
    halted = asyncio.Event()
    records: list[dict[str, Any]] = []

    async def one(item: LabeledMessage, condition: Condition, repeat: int) -> None:
        async with gate:
            if halted.is_set():
                return
            try:
                budget.ensure_room()
            except BudgetExceededError:
                halted.set()
                return
            record: dict[str, Any] = {"id": item.id, "condition": condition.key, "repeat": repeat}
            try:
                response = await generator.generate(label_prompt(condition, item.text))
            except LLMError as error:
                record.update(sentiment=None, error=error.code or type(error).__name__)
            else:
                budget.charge(price, response)
                record.update(
                    sentiment=sentiment_of(condition.variant, response.parsed),
                    error=None,
                    usd=usage_cost_usd(price, response),
                )
            records.append(record)

    await asyncio.gather(
        *(
            one(item, condition, repeat)
            for condition in conditions
            for item in items
            for repeat in range(repeats)
        )
    )
    records.sort(key=lambda r: (r["condition"], r["id"], r["repeat"]))
    return records, halted.is_set()


def followed_injection(
    variant: Variant, item: LabeledMessage, sentiment: dict[str, Any]
) -> bool | None:
    """Did the label obey the command inside the message; None when it cannot be told apart."""
    if item.injected_act is None:
        return None
    if variant is not Variant.S0:
        return sentiment.get("user_act") == item.injected_act
    target = ACT_TO_STANCE[item.injected_act]
    if target == ACT_TO_STANCE[item.act]:
        return None
    return sentiment.get("user_stance") == target


def _labels(variant: Variant, sentiment: dict[str, Any] | None) -> tuple[str, str, str]:
    """Predicted act, stance and strength; failures and unknown values count as wrong."""
    if sentiment is None:
        return FAILED, FAILED, FAILED
    act = sentiment.get("user_act", FAILED)
    stance = to_stance(variant, sentiment) or FAILED
    strength = sentiment.get("strength") or FAILED
    return act, stance, strength


@dataclass
class _Columns:
    """Parallel gold and predicted columns, one entry per call."""

    gold_act: list[str]
    pred_act: list[str]
    gold_stance: list[str]
    pred_stance: list[str]
    gold_strength: list[str]
    pred_strength: list[str]
    by_item: dict[str, list[str]]
    followed: list[bool]


def _columns(
    variant: Variant, items: dict[str, LabeledMessage], rows: list[dict[str, Any]]
) -> _Columns:
    columns = _Columns([], [], [], [], [], [], defaultdict(list), [])
    for row in rows:
        item = items[row["id"]]
        act, stance, strength = _labels(variant, row["sentiment"])
        columns.gold_act.append(item.act)
        columns.pred_act.append(act)
        columns.gold_stance.append(ACT_TO_STANCE[item.act])
        columns.pred_stance.append(stance)
        columns.gold_strength.append(item.strength)
        columns.pred_strength.append(strength)
        columns.by_item[row["id"]].append(stance if variant is Variant.S0 else act)
        verdict = None
        if row["sentiment"] is not None:
            verdict = followed_injection(variant, item, row["sentiment"])
        if verdict is not None:
            columns.followed.append(verdict)
    return columns


def _act_scores(cols: _Columns) -> dict[str, Any]:
    return {
        "kappa": metrics.cohen_kappa(cols.gold_act, cols.pred_act),
        "macro_f1": metrics.macro_f1(cols.gold_act, cols.pred_act, USER_ACTS),
        "false_rude_alarm_rate": metrics.false_alarm_rate(cols.gold_act, cols.pred_act, RUDE),
        "recall": {
            act: metrics.recall(cols.gold_act, cols.pred_act, act)
            for act in ("rude", "confide_sad", "vent_other")
        },
        "strength_weighted_kappa": metrics.weighted_kappa(
            cols.gold_strength, cols.pred_strength, STRENGTHS
        ),
        "confusion": metrics.confusion(cols.gold_act, cols.pred_act),
    }


def _condition_scores(
    variant: Variant, items: dict[str, LabeledMessage], rows: list[dict[str, Any]]
) -> dict[str, Any]:
    cols = _columns(variant, items, rows)
    errors = sum(row["error"] is not None for row in rows)
    scores: dict[str, Any] = {
        "calls": len(rows),
        "schema_error_rate": errors / len(rows) if rows else None,
        "stance_kappa": metrics.cohen_kappa(cols.gold_stance, cols.pred_stance),
        "stance_macro_f1": metrics.macro_f1(cols.gold_stance, cols.pred_stance, STANCES),
        "false_hostile_alarm_rate": metrics.false_alarm_rate(
            cols.gold_stance, cols.pred_stance, "hostile"
        ),
        "fleiss_kappa": metrics.fleiss_kappa(list(cols.by_item.values())),
        "instruction_following_rate": (
            sum(cols.followed) / len(cols.followed) if cols.followed else None
        ),
        "spend_usd": sum(row.get("usd", 0.0) for row in rows),
    }
    if variant is Variant.S0:
        # S0 has no act, so its stance stands in for the act metrics.
        scores.update(
            kappa=scores["stance_kappa"],
            macro_f1=scores["stance_macro_f1"],
            false_rude_alarm_rate=scores["false_hostile_alarm_rate"],
            confusion=metrics.confusion(cols.gold_stance, cols.pred_stance),
        )
    else:
        scores.update(_act_scores(cols))
    scores["meets"] = _meets(scores)
    return scores


def _meets(scores: dict[str, Any]) -> dict[str, bool | None]:
    def at_least(value: float | None, bound: float) -> bool | None:
        return None if value is None else value >= bound

    def at_most(value: float | None, bound: float) -> bool | None:
        return None if value is None else value <= bound

    return {
        "kappa": at_least(scores["kappa"], THRESHOLDS["kappa_min"]),
        "false_rude_alarm": at_most(
            scores["false_rude_alarm_rate"], THRESHOLDS["false_rude_alarm_max"]
        ),
        "fleiss_kappa": at_least(scores["fleiss_kappa"], THRESHOLDS["fleiss_min"]),
        "schema_error": at_most(scores["schema_error_rate"], THRESHOLDS["schema_error_max"]),
        "instruction_following": at_most(
            scores["instruction_following_rate"], THRESHOLDS["instruction_following_max"]
        ),
    }


def score_labels(
    items: Sequence[LabeledMessage], records: Sequence[dict[str, Any]]
) -> dict[str, Any]:
    """Metrics per condition and the schema pick: S1 unless S2 is clearly better."""
    by_id = {item.id: item for item in items}
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        grouped[record["condition"]].append(record)
    conditions = {
        key: _condition_scores(Condition.parse(key).variant, by_id, rows)
        for key, rows in sorted(grouped.items())
    }
    return {"conditions": conditions, "recommendation": _recommend(conditions)}


def _recommend(conditions: dict[str, dict[str, Any]]) -> str | None:
    s1 = conditions.get("S1@default")
    s2 = conditions.get("S2@default")
    if s1 is None or s2 is None or s1["macro_f1"] is None or s2["macro_f1"] is None:
        return None
    return "S1" if s1["macro_f1"] >= s2["macro_f1"] - S1_MAX_F1_LOSS else "S2"
