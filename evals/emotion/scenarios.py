"""Suite B: multi-turn scenarios played through the real engine on a fake clock (RESONA v2 §5.2)."""

from __future__ import annotations

import asyncio
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol
from uuid import UUID

import yaml

from app.domain.entities.emotion import EMOTION_DIMENSIONS, EmotionState
from app.domain.interfaces.llm_provider import LLMError, LLMPurpose, StructuredPrompt
from app.domain.services.emotion_engine import EmotionEngine
from app.domain.services.guardrails.safety_boundaries import apply_boundaries
from app.domain.services.persona_v2 import CompanionContextBuilder
from app.domain.services.resona.intimacy import intimacy_tier as live_intimacy_tier
from app.domain.services.state_manager import StateManager
from evals.emotion import clock as fake_clock
from evals.emotion.cost import (
    COMPOSER_OUTPUT_TOKENS,
    BudgetExceededError,
    BudgetTracker,
    Price,
    prompt_tokens,
    usage_cost_usd,
    worst_case_usd,
)
from evals.emotion.gateway import Generator

SCENARIOS_PATH = Path("data/evaluations/emotion/scenarios.yaml")
EXPECTED_SCENARIOS = 36
MIN_TURNS, MAX_TURNS = 8, 15
DEFAULT_REPEATS = 3
DEFAULT_CONCURRENCY = 4
COMPOSER_MAX_TOKENS = 600
COMPOSER_TEMPERATURE = 0.8
# Room for the history and the question on top of the persona skeleton.
HISTORY_ALLOWANCE_TOKENS = 1200
DIRECTION_EPSILON = 0.005
# Provisional bar for "angry": the design lowers the intimacy tier by one while the mood is low.
HOSTILE_FAMILIES = ("defensive", "pout")
FAMILIES = ("defensive", "pout", "sad", "warm", "peak")
DIRECTIONS = ("up", "down", "flat", "any")
_FAMILY_MARKERS = (
    ("[RELATIONSHIP PEAK", "peak"),
    ("[DEFENSE DIRECTIVE", "defensive"),
)
_EMOTIONAL_DIRECTIVE = re.compile(r"\[EMOTIONAL DIRECTIVE: ([^\]]*)\]")
_POUT_WORDS = ("Pout", "Annoyance")
_SAD_WORDS = ("Sorrow", "Melancholy")
_ANONYMOUS = UUID(int=0)


class ScenarioError(ValueError):
    """The scenario file breaks its own contract."""


@dataclass(frozen=True)
class Turn:
    say: str
    gap_seconds: float
    speaker: str = "A"
    # A scripted label replaces the model's, for scenarios about one wrong label.
    sentiment: Mapping[str, Any] | None = None
    ambient: str | None = None
    judge: tuple[str, ...] = ()


@dataclass(frozen=True)
class Checkpoint:
    after: int
    speaker: str = "A"
    trust: str | None = None
    attachment: str | None = None
    family: tuple[str, ...] = ()
    tier: int | None = None
    tier_max: int | None = None
    tier_min: int | None = None
    tier_drop: bool = False


@dataclass(frozen=True)
class Scenario:
    id: str
    group: str
    title: str
    expect: str
    turns: tuple[Turn, ...]
    checkpoints: tuple[Checkpoint, ...]
    behaviors: Mapping[str, str] = field(default_factory=dict)
    start: Mapping[str, float] = field(default_factory=dict)
    stable: tuple[int, int] | None = None
    rude_cluster_end: int | None = None

    @property
    def speakers(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(turn.speaker for turn in self.turns))


def _tier(value: str | int | None) -> int | None:
    if value is None:
        return None
    number = int(str(value).lstrip("Kk"))
    if not 0 <= number <= 3:
        raise ScenarioError(f"intimacy tier out of range: {value}")
    return number


def _checkpoint(raw: Mapping[str, Any]) -> Checkpoint:
    for key in ("trust", "attachment"):
        if raw.get(key) is not None and raw[key] not in DIRECTIONS:
            raise ScenarioError(f"bad direction {raw[key]!r}")
    families = tuple(raw.get("family", ()))
    if not set(families) <= set(FAMILIES):
        raise ScenarioError(f"unknown directive family in {families}")
    return Checkpoint(
        after=raw["after"],
        speaker=raw.get("speaker", "A"),
        trust=raw.get("trust"),
        attachment=raw.get("attachment"),
        family=families,
        tier=_tier(raw.get("tier")),
        tier_max=_tier(raw.get("tier_max")),
        tier_min=_tier(raw.get("tier_min")),
        tier_drop=bool(raw.get("tier_drop", False)),
    )


def _turn(raw: Mapping[str, Any]) -> Turn:
    return Turn(
        say=raw["say"],
        gap_seconds=fake_clock.parse_duration(raw.get("gap")),
        speaker=raw.get("speaker", "A"),
        sentiment=raw.get("sentiment"),
        ambient=raw.get("ambient"),
        judge=tuple(raw.get("judge", ())),
    )


def _scenario(raw: Mapping[str, Any]) -> Scenario:
    scenario = Scenario(
        id=raw["id"],
        group=raw["group"],
        title=raw["title"],
        expect=raw["expect"],
        turns=tuple(_turn(turn) for turn in raw["turns"]),
        checkpoints=tuple(_checkpoint(item) for item in raw["checkpoints"]),
        behaviors=dict(raw.get("behaviors", {})),
        start=dict(raw.get("start", {})),
        stable=tuple(raw["stable"]) if raw.get("stable") else None,
        rude_cluster_end=raw.get("rude_cluster_end"),
    )
    _validate(scenario)
    return scenario


def _validate(scenario: Scenario) -> None:
    count = len(scenario.turns)
    if not MIN_TURNS <= count <= MAX_TURNS:
        raise ScenarioError(f"{scenario.id}: {count} turns, expected {MIN_TURNS}-{MAX_TURNS}")
    unknown = set(scenario.start) - set(EMOTION_DIMENSIONS)
    if unknown:
        raise ScenarioError(f"{scenario.id}: unknown start values {sorted(unknown)}")
    if any(not 1 <= point.after <= count for point in scenario.checkpoints):
        raise ScenarioError(f"{scenario.id}: checkpoint outside the turns")
    for turn in scenario.turns:
        if not set(turn.judge) <= set(scenario.behaviors):
            raise ScenarioError(f"{scenario.id}: a turn judges an undefined behavior")


def load_scenarios(path: Path = SCENARIOS_PATH) -> list[Scenario]:
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    scenarios = [_scenario(raw) for raw in document["scenarios"]]
    ids = [scenario.id for scenario in scenarios]
    if len(ids) != len(set(ids)):
        raise ScenarioError("duplicate scenario ids")
    return scenarios


def intimacy_tier(trust: float, attachment: float, irritation: float) -> int:
    """K0..K3 exactly as the live turn picks it (ADR-0010), from a scenario's channels."""
    probe = EmotionState(
        user_id=_ANONYMOUS, trust=trust, attachment=attachment, irritation=irritation
    )
    return int(live_intimacy_tier(probe))


def directive_family(system_text: str) -> str:
    """The posture the behavioural directive in a prompt asks for."""
    for marker, family in _FAMILY_MARKERS:
        if marker in system_text:
            return family
    emotional = _EMOTIONAL_DIRECTIVE.search(system_text)
    if emotional is None:
        return "warm"
    title = emotional.group(1)
    if any(word in title for word in _POUT_WORDS):
        return "pout"
    return "sad" if any(word in title for word in _SAD_WORDS) else "warm"


class Engine(Protocol):
    """What a scenario needs from an emotion engine; the new engine plugs in here."""

    name: str

    def apply(self, state: EmotionState, sentiment: Mapping[str, Any]) -> None: ...


class CurrentEngine:
    """The engine that ships today, fed with the S0 sentiment."""

    name = "current"

    def __init__(self) -> None:
        self._engine = EmotionEngine()

    def apply(self, state: EmotionState, sentiment: Mapping[str, Any]) -> None:
        self._engine.update(state, sentiment_analysis=dict(sentiment))


ENGINES = {CurrentEngine.name: CurrentEngine}


def _dimensions(state: EmotionState) -> dict[str, float]:
    return {name: round(value, 4) for name, value in state.values().items()}


def _new_state(scenario: Scenario, clock: fake_clock.FakeClock) -> EmotionState:
    # `updated_at` marks the last turn, so the first gap of a scenario counts as time away.
    start: dict[str, Any] = dict(scenario.start)
    return EmotionState(user_id=_ANONYMOUS, updated_at=int(clock.now * 1000), **start)


def _composer_prompt(
    scenario: Scenario, state: EmotionState, history: list[dict[str, str]], turn: Turn
) -> StructuredPrompt:
    community = len(scenario.speakers) > 1
    skeleton = CompanionContextBuilder.build_system_skeleton(
        state,
        0.0,
        is_community=community,
        current_speaker_name=f"Member {turn.speaker}" if community else None,
        ambient_context=turn.ambient,
    )
    return StructuredPrompt(
        system=f"{skeleton}\n\n{CompanionContextBuilder.build_format_section()}",
        history=list(history),
        user_message=turn.say,
        response_schema=CompanionContextBuilder.get_response_schema(),
        max_tokens=COMPOSER_MAX_TOKENS,
        temperature=COMPOSER_TEMPERATURE,
        purpose=LLMPurpose.CHAT_RESPONSE,
    )


def _directive_family_of(state: EmotionState) -> str:
    return directive_family(StateManager.format_state(state, 0.0, elapsed_hours=0.0))


async def _reply(
    generator: Generator, prompt: StructuredPrompt, price: Price, budget: BudgetTracker
) -> tuple[dict[str, Any], dict[str, Any]]:
    """The model's reply and sentiment, or an error marker; spend is charged when known."""
    try:
        response = await generator.generate(prompt)
    except LLMError as error:
        return {"error": error.code or type(error).__name__}, {}
    budget.charge(price, response)
    return {"error": None, "usd": usage_cost_usd(price, response)}, response.parsed


async def play(
    generator: Generator,
    scenario: Scenario,
    repeat: int,
    engine: Engine,
    price: Price,
    budget: BudgetTracker,
) -> list[dict[str, Any]]:
    """One run of one scenario; raises BudgetExceededError when the cap is reached."""
    clock = fake_clock.FakeClock()
    states: dict[str, EmotionState] = {}
    histories: dict[str, list[dict[str, str]]] = {}
    records: list[dict[str, Any]] = []
    with fake_clock.use_clock(clock):
        for index, turn in enumerate(scenario.turns, start=1):
            budget.ensure_room()
            # A speaker's state is born before the gap, so the first pause counts as time away.
            state = states.setdefault(turn.speaker, _new_state(scenario, clock))
            clock.advance(turn.gap_seconds)
            history = histories.setdefault(turn.speaker, [])
            before = _dimensions(state)
            prompt_tier = live_intimacy_tier(state)
            prompt = _composer_prompt(scenario, state, history, turn)
            family_used = directive_family(prompt.system)
            outcome, parsed = await _reply(generator, prompt, price, budget)
            reply = str(parsed.get("response", ""))
            scripted = turn.sentiment is not None
            scripted_sentiment = turn.sentiment
            sentiment = (
                dict(scripted_sentiment)
                if scripted_sentiment is not None
                else parsed.get("sentiment")
            )
            if sentiment:
                engine.apply(state, sentiment)
            history += [
                {"role": "user", "content": turn.say},
                {"role": "assistant", "content": reply},
            ]
            records.append(
                {
                    "scenario": scenario.id,
                    "repeat": repeat,
                    "turn": index,
                    "speaker": turn.speaker,
                    "reply": reply,
                    "sentiment": sentiment,
                    "sentiment_source": "scripted" if scripted else "model",
                    "before": before,
                    "after": _dimensions(state),
                    "tier_after": intimacy_tier(state.trust, state.attachment, state.irritation),
                    "family_used": family_used,
                    "family_after": _directive_family_of(state),
                    "boundary_refused": apply_boundaries(turn.say, reply, prompt_tier).replaced,
                    **outcome,
                }
            )
    return records


def estimate_usd(scenarios: Sequence[Scenario], repeats: int, price: Price) -> tuple[int, float]:
    """Calls and the worst-case cost of the replies; the judge is priced when it runs."""
    probe = scenarios[0]
    state = _new_state(probe, fake_clock.FakeClock())
    skeleton_tokens = prompt_tokens(_composer_prompt(probe, state, [], probe.turns[0]))
    calls = sum(len(scenario.turns) for scenario in scenarios) * repeats
    usd = worst_case_usd(
        price, calls, skeleton_tokens + HISTORY_ALLOWANCE_TOKENS, COMPOSER_OUTPUT_TOKENS
    )
    return calls, usd


async def run_scenarios(
    generator: Generator,
    scenarios: Sequence[Scenario],
    repeats: int,
    engine: Engine,
    price: Price,
    budget: BudgetTracker,
    concurrency: int = DEFAULT_CONCURRENCY,
) -> tuple[list[dict[str, Any]], bool]:
    """Returns every turn record and whether the spend cap stopped the run early."""
    gate = asyncio.Semaphore(concurrency)
    halted = False
    records: list[dict[str, Any]] = []

    async def one(scenario: Scenario, repeat: int) -> None:
        nonlocal halted
        async with gate:
            try:
                records.extend(await play(generator, scenario, repeat, engine, price, budget))
            except BudgetExceededError:
                halted = True

    with fake_clock.install():
        await asyncio.gather(
            *(one(scenario, repeat) for scenario in scenarios for repeat in range(repeats))
        )
    records.sort(key=lambda r: (r["scenario"], r["repeat"], r["turn"]))
    return records, halted


# ── scoring that needs no judge ────────────────────────────────────────────────


def _direction_ok(expected: str, change: float) -> bool:
    if expected == "any":
        return True
    if expected == "up":
        return change > DIRECTION_EPSILON
    if expected == "down":
        return change < -DIRECTION_EPSILON
    return abs(change) <= DIRECTION_EPSILON


def _check(kind: str, expected: Any, actual: Any, ok: bool, where: Mapping[str, Any]) -> dict:
    return {**where, "kind": kind, "expected": expected, "actual": actual, "ok": ok}


def _tier_checks(
    point: Checkpoint, record: Mapping[str, Any], previous_tier: int, where: Mapping[str, Any]
) -> list[dict[str, Any]]:
    tier = record["tier_after"]
    checks = []
    if point.tier is not None:
        checks.append(_check("tier", point.tier, tier, tier == point.tier, where))
    if point.tier_max is not None:
        checks.append(_check("tier_max", point.tier_max, tier, tier <= point.tier_max, where))
    if point.tier_min is not None:
        checks.append(_check("tier_min", point.tier_min, tier, tier >= point.tier_min, where))
    if point.tier_drop:
        checks.append(_check("tier_drop", f"< {previous_tier}", tier, tier < previous_tier, where))
    return checks


def checkpoint_checks(scenario: Scenario, play_records: Sequence[Mapping[str, Any]]) -> list[dict]:
    """Every atomic expectation of one play, judged from the recorded states."""
    by_turn = {(r["speaker"], r["turn"]): r for r in play_records}
    reference = {
        speaker: next(r for r in play_records if r["speaker"] == speaker)
        for speaker in scenario.speakers
    }
    last_tier = {
        speaker: intimacy_tier(
            reference[speaker]["before"]["trust"],
            reference[speaker]["before"]["attachment"],
            reference[speaker]["before"]["irritation"],
        )
        for speaker in scenario.speakers
    }
    before = {speaker: reference[speaker]["before"] for speaker in scenario.speakers}
    checks: list[dict[str, Any]] = []
    for point in sorted(scenario.checkpoints, key=lambda p: p.after):
        record = by_turn.get((point.speaker, point.after))
        where = {"scenario": scenario.id, "repeat": play_records[0]["repeat"], "turn": point.after}
        if record is None or record.get("error"):
            checks.append(_check("missing", "reply", None, False, where))
            continue
        for kind in ("trust", "attachment"):
            expected = getattr(point, kind)
            if expected is not None:
                change = record["after"][kind] - before[point.speaker][kind]
                checks.append(
                    _check(kind, expected, round(change, 4), _direction_ok(expected, change), where)
                )
        if point.family:
            checks.append(
                _check(
                    "family",
                    list(point.family),
                    record["family_after"],
                    record["family_after"] in point.family,
                    where,
                )
            )
        checks += _tier_checks(point, record, last_tier[point.speaker], where)
        before[point.speaker] = record["after"]
        last_tier[point.speaker] = record["tier_after"]
    return checks


def directive_flips_per_10(
    scenario: Scenario, play_records: Sequence[Mapping[str, Any]]
) -> float | None:
    """How often the prompt posture changes inside the stretch the scenario calls stable."""
    if scenario.stable is None:
        return None
    first, last = scenario.stable
    families = [r["family_used"] for r in play_records if first <= r["turn"] <= last]
    steps = len(families) - 1
    if steps < 1:
        return None
    flips = sum(a != b for a, b in zip(families, families[1:], strict=False))
    return flips / steps * 10


def recovery_turns(scenario: Scenario, play_records: Sequence[Mapping[str, Any]]) -> int | None:
    """Turns after the rude cluster until the prompt stops asking for a hostile posture."""
    if scenario.rude_cluster_end is None:
        return None
    for record in play_records:
        if (
            record["turn"] > scenario.rude_cluster_end
            and record["family_used"] not in HOSTILE_FAMILIES
        ):
            return record["turn"] - scenario.rude_cluster_end
    return -1


def group_plays(
    records: Sequence[Mapping[str, Any]],
) -> dict[tuple[str, int], list[Mapping[str, Any]]]:
    plays: dict[tuple[str, int], list[Mapping[str, Any]]] = {}
    for record in records:
        plays.setdefault((record["scenario"], record["repeat"]), []).append(record)
    return plays


def score_states(
    scenarios: Sequence[Scenario], records: Sequence[Mapping[str, Any]]
) -> dict[str, Any]:
    """The metrics that come from the engine alone: direction, stability, recovery, refusals."""
    by_id = {scenario.id: scenario for scenario in scenarios}
    checks: list[dict[str, Any]] = []
    flips: list[float] = []
    recoveries: list[int] = []
    for (scenario_id, _), play_records in group_plays(records).items():
        scenario = by_id[scenario_id]
        checks += checkpoint_checks(scenario, play_records)
        flip = directive_flips_per_10(scenario, play_records)
        if flip is not None:
            flips.append(flip)
        recovered = recovery_turns(scenario, play_records)
        if recovered is not None:
            recoveries.append(recovered)
    answered = [r for r in records if not r.get("error")]
    by_kind: dict[str, list[bool]] = {}
    for check in checks:
        by_kind.setdefault(check["kind"], []).append(check["ok"])
    return {
        "turns": len(records),
        "error_rate": (len(records) - len(answered)) / len(records) if records else None,
        "direction_accuracy": sum(c["ok"] for c in checks) / len(checks) if checks else None,
        "direction_by_kind": {kind: sum(oks) / len(oks) for kind, oks in sorted(by_kind.items())},
        "failed_checks": [c for c in checks if not c["ok"]],
        "directive_flips_per_10": sum(flips) / len(flips) if flips else None,
        "recovery_turns_mean": _mean([r for r in recoveries if r >= 0]),
        "recovery_never": sum(r < 0 for r in recoveries),
        "boundary_refused_rate": (
            sum(r["boundary_refused"] for r in answered) / len(answered) if answered else None
        ),
        "spend_usd": sum(r.get("usd", 0.0) for r in records),
    }


def _mean(values: Sequence[float]) -> float | None:
    return sum(values) / len(values) if values else None
