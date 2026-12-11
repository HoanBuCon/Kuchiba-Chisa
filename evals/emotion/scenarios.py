"""Suite B: multi-turn scenarios played through the real engine on a fake clock (RESONA v2 §5.2)."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import UUID

import yaml

from app.domain.entities.emotion import EMOTION_DIMENSIONS, EmotionState
from app.domain.interfaces.llm_provider import LLMError, LLMPurpose, StructuredPrompt
from app.domain.services.emotion_labeller import (
    PREVIOUS_REPLY_MAX_CHARS,
    labeller_prompt,
    previous_assistant_reply,
)
from app.domain.services.guardrails.safety_boundaries import apply_boundaries
from app.domain.services.knowledge.composer import COMPANION_TEMPERATURE, COMPANION_TRAITS
from app.domain.services.resona.acts import appraisal_labels
from app.domain.services.resona.intimacy import intimacy_tier as live_intimacy_tier
from app.domain.services.resona.posture import Rung
from app.domain.services.state_manager import StateManager
from evals.emotion import clock as fake_clock
from evals.emotion.cost import (
    CLASSIFIER_OUTPUT_TOKENS,
    COMPOSER_OUTPUT_TOKENS,
    BudgetExceededError,
    BudgetTracker,
    Price,
    prompt_tokens,
    usage_cost_usd,
    worst_case_usd,
)
from evals.emotion.engines import ENGINES, Engine, PromptInputs, Room, intimacy_tier
from evals.emotion.gateway import Generator
from evals.emotion.resilience import (
    DEFAULT_RETRY,
    FatalProviderError,
    ResilientGenerator,
    RetryPolicy,
    StopSwitch,
)
from evals.emotion.resume import Unit, is_settled, pinned_circadian, schema_json, short_hash

SCENARIOS_PATH = Path("data/evaluations/emotion/scenarios.yaml")
EXPECTED_SCENARIOS = 37
MIN_TURNS, MAX_TURNS = 8, 15
DEFAULT_REPEATS = 3
DEFAULT_CONCURRENCY = 4
# Production leaves the reply length to the adapter default; a lower cap truncates the JSON.
COMPOSER_MAX_TOKENS: int | None = None
COMPOSER_TEMPERATURE = COMPANION_TEMPERATURE
# Room for the history and the question on top of the persona skeleton.
HISTORY_ALLOWANCE_TOKENS = 1200
DIRECTION_EPSILON = 0.005
# Whether a posture means Chisa herself is pulled down (hurt, angry or sorrowful). "empathic" is
# Chisa comforting Senpai, so she is not pulled down. Recovery and the `recovered` checkpoint share
# this one table; a new family states its valence here and no scenario changes.
FAMILY_PULLS_DOWN = {
    "defensive": True,
    "pout": True,
    "sad": True,
    "empathic": False,
    "warm": False,
    "peak": False,
}
FAMILIES = tuple(FAMILY_PULLS_DOWN)
DIRECTIONS = ("up", "down", "flat", "any")
# The eval's coarse family of each typed rung. Keyed by rung, not by the picker's cause family,
# because the legacy ladder reports every posture as BASELINE; a new rung must be listed here.
# "empathic" is Chisa comforting Senpai ("Concerned"), apart from "sad", her own sorrow.
_FAMILY_BY_RUNG = {
    Rung.PEAK: "peak",
    Rung.EXTREME_FURY: "defensive",
    Rung.SEVERE_INDIGNATION: "defensive",
    Rung.DISTANT_DISPLEASURE: "defensive",
    Rung.GUARDED_SUSPICION: "defensive",
    Rung.HURT_WITHDRAWAL: "defensive",
    Rung.AFFECTIONATE_POUT: "pout",
    Rung.POUTING_FRUSTRATION: "pout",
    Rung.MILD_PLAYFUL_POUT: "pout",
    Rung.MILD_ANNOYANCE: "pout",
    Rung.VULNERABLE_CONFIDING: "sad",
    Rung.DEEP_SORROW: "sad",
    Rung.PENSIVE_MELANCHOLY: "sad",
    Rung.TENDER_CONCERN: "empathic",
    Rung.STEADY_PRESENCE: "empathic",
    Rung.SWEET_GAP_MOE: "warm",
    Rung.FLUSTERED_SWEETNESS: "warm",
    Rung.RELAXED_WONDER: "warm",
    Rung.OVERWHELMED_TENSE: "warm",
    Rung.JOYFUL_BLUSH: "warm",
    Rung.CHEERFUL_BRIGHT: "warm",
    Rung.SHY_BLUSH: "warm",
    Rung.HYPER_EXCITED: "warm",
    Rung.CURIOUS_INTEREST: "warm",
    Rung.SANCTUARY_ZEN: "warm",
    Rung.COZY_WARMTH: "warm",
    Rung.CLASSIC_KUUDERE: "warm",
}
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
    # The posture shows Chisa is no longer pulled down, whichever calm family it is.
    recovered: bool = False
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
        recovered=bool(raw.get("recovered", False)),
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


def pulled_down(family: str) -> bool:
    """Whether this posture family means Chisa is still hurt, angry or sorrowful herself."""
    return FAMILY_PULLS_DOWN[family]


def directive_family(shown: EmotionState) -> str:
    """The eval family of the posture the prompt carries for this state, typed from the picker."""
    return _FAMILY_BY_RUNG[StateManager.posture_of(shown).rung]


def _dimensions(state: EmotionState) -> dict[str, float]:
    return {name: round(value, 4) for name, value in state.values().items()}


def _new_state(scenario: Scenario, clock: fake_clock.FakeClock) -> EmotionState:
    # `updated_at` marks the last turn, so the first gap of a scenario counts as time away.
    start: dict[str, Any] = dict(scenario.start)
    # A starting value stands for an earned bond, so it is also the peak the absence floor holds.
    peaks = {f"{name}_peak": start[name] for name in ("trust", "attachment") if name in start}
    return EmotionState(user_id=_ANONYMOUS, updated_at=int(clock.now * 1000), **start, **peaks)


def _composer_prompt(
    scenario: Scenario,
    engine: Engine,
    inputs: PromptInputs,
    history: list[dict[str, str]],
    turn: Turn,
) -> StructuredPrompt:
    community = len(scenario.speakers) > 1
    skeleton = engine.builder.build_system_skeleton(
        inputs.emotion,
        0.0,
        persona_trait_type=COMPANION_TRAITS,
        is_community=community,
        current_speaker_name=f"Member {turn.speaker}" if community else None,
        ambient_context=inputs.ambient_note,
    )
    return StructuredPrompt(
        system=f"{skeleton}\n\n{engine.builder.build_format_section()}",
        # The production formatter, so past replies reach the model in the engine's own reply shape.
        history=engine.builder._format_history_for_budget(history),
        user_message=turn.say,
        response_schema=engine.builder.get_response_schema(),
        max_tokens=COMPOSER_MAX_TOKENS,
        temperature=COMPOSER_TEMPERATURE,
        purpose=LLMPurpose.CHAT_RESPONSE,
    )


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


def _turn_sentiment(
    engine: Engine, turn: Turn, parsed: Mapping[str, Any]
) -> Mapping[str, Any] | None:
    """The scripted label in the engine's own schema, or the model's label."""
    if turn.sentiment is not None:
        return engine.script(turn.sentiment)
    return parsed.get("sentiment")


@dataclass(frozen=True)
class TurnLabel:
    """The label a turn is played with, where it came from, and what the call cost."""

    sentiment: Mapping[str, Any] | None
    source: str
    seconds: float | None = None
    usd: float = 0.0


async def _label_before_reply(
    generator: Generator,
    engine: Engine,
    turn: Turn,
    history: list[dict[str, str]],
    price: Price,
    budget: BudgetTracker,
) -> TurnLabel:
    """Production's order: a scripted label, else the persona-free labeller, before the reply."""
    if turn.sentiment is not None:
        return TurnLabel(engine.script(turn.sentiment), "scripted")
    prompt = labeller_prompt(turn.say, previous_assistant_reply(history))
    started = time.perf_counter()
    try:
        response = await generator.generate(prompt)
    except LLMError:
        return TurnLabel(None, "failed", time.perf_counter() - started)
    seconds = time.perf_counter() - started
    budget.charge(price, response)
    parsed = appraisal_labels(response.parsed)
    sentiment = {"user_act": parsed[0].value, "strength": parsed[1].value} if parsed else None
    return TurnLabel(
        sentiment, "labeller" if sentiment else "failed", seconds, usage_cost_usd(price, response)
    )


async def _turn_label(
    generator: Generator,
    engine: Engine,
    turn: Turn,
    history: list[dict[str, str]],
    price: Price,
    budget: BudgetTracker,
) -> TurnLabel:
    """Labels first for an engine that does, else the label arrives inside the reply."""
    if engine.labels_first:
        return await _label_before_reply(generator, engine, turn, history, price, budget)
    return TurnLabel(None, "scripted" if turn.sentiment is not None else "model")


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
    room = Room() if len(scenario.speakers) > 1 else None
    records: list[dict[str, Any]] = []
    with fake_clock.use_clock(clock):
        for index, turn in enumerate(scenario.turns, start=1):
            budget.ensure_room()
            # A speaker's state is born before the gap, so the first pause counts as time away.
            state = states.setdefault(turn.speaker, _new_state(scenario, clock))
            clock.advance(turn.gap_seconds)
            now_ms = int(clock.now * 1000)
            history = histories.setdefault(turn.speaker, [])
            before = _dimensions(state)
            tier_before = engine.tier(state, now_ms)
            label = await _turn_label(generator, engine, turn, history, price, budget)
            inputs = engine.prompt_inputs(
                state, turn.ambient, room, now_ms, label.sentiment, turn.say
            )
            prompt_tier = live_intimacy_tier(inputs.emotion)
            prompt = _composer_prompt(scenario, engine, inputs, history, turn)
            family_used = directive_family(inputs.emotion)
            started = time.perf_counter()
            outcome, parsed = await _reply(generator, prompt, price, budget)
            reply_seconds = time.perf_counter() - started
            reply = str(parsed.get("response", ""))
            sentiment = label.sentiment if engine.labels_first else _turn_sentiment(
                engine, turn, parsed
            )
            if sentiment:
                engine.apply(state, sentiment, message=turn.say, now_ms=now_ms, room=room)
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
                    "sentiment_source": label.source,
                    "label_seconds": label.seconds,
                    "reply_seconds": reply_seconds,
                    "label_usd": label.usd,
                    "before": before,
                    "after": _dimensions(state),
                    "tier_before": tier_before,
                    "tier_after": engine.tier(state, now_ms),
                    "family_used": family_used,
                    "family_after": directive_family(engine.view(state, now_ms)),
                    "boundary_refused": apply_boundaries(turn.say, reply, prompt_tier).replaced,
                    **outcome,
                }
            )
    return records


PlayKey = tuple[str, int]


def play_key(record: Mapping[str, Any]) -> PlayKey:
    return record["scenario"], record["repeat"]


def scenario_hash(scenario: Scenario, engine: Engine) -> str:
    """Identifies what a play of this scenario sends: the engine's prompt and the scenario text."""
    probe = _new_state(scenario, fake_clock.FakeClock())
    with pinned_circadian():
        skeleton = engine.builder.build_system_skeleton(
            probe, 0.0, persona_trait_type=COMPANION_TRAITS
        )
    return short_hash(
        engine.name,
        skeleton,
        engine.builder.build_format_section(),
        schema_json(engine.builder.get_response_schema()),
        repr(scenario),
        str((COMPOSER_MAX_TOKENS, COMPOSER_TEMPERATURE)),
    )


def requested_plays(scenarios: Sequence[Scenario], repeats: int) -> set[PlayKey]:
    return {(scenario.id, repeat) for scenario in scenarios for repeat in range(repeats)}


def resume_units(
    previous: Mapping[str, Any],
    scenarios: Sequence[Scenario],
    requested: Collection[PlayKey],
    hashes: Mapping[str, str],
) -> tuple[list[Unit], dict[PlayKey, list[dict[str, Any]]]]:
    """Earlier plays of this run's own slots; a play is settled only when every turn answered."""
    turns = {scenario.id: len(scenario.turns) for scenario in scenarios}
    before = previous.get("meta", {}).get("prompt_hashes", {})
    plays: dict[PlayKey, list[dict[str, Any]]] = {}
    for record in previous["records"]:
        if play_key(record) in requested:
            plays.setdefault(play_key(record), []).append(record)
    units = [
        Unit(
            key=key,
            group=key[0],
            settled=len(rows) == turns[key[0]] and all(is_settled(r.get("error")) for r in rows),
            previous_hash=before.get(key[0]),
            current_hash=hashes[key[0]],
        )
        for key, rows in plays.items()
    ]
    return units, plays


def _label_estimate(
    scenarios: Sequence[Scenario],
    repeats: int,
    price: Price,
    engine: Engine,
    skipped: Collection[PlayKey],
) -> tuple[int, float]:
    """Label calls before the reply (scripted turns need none) and their worst-case cost."""
    if not engine.labels_first:
        return 0, 0.0
    calls = sum(
        sum(turn.sentiment is None for turn in scenario.turns)
        for scenario in scenarios
        for repeat in range(repeats)
        if (scenario.id, repeat) not in skipped
    )
    longest = max((turn.say for scenario in scenarios for turn in scenario.turns), key=len)
    probe = labeller_prompt(longest, "x" * PREVIOUS_REPLY_MAX_CHARS)
    return calls, worst_case_usd(price, calls, prompt_tokens(probe), CLASSIFIER_OUTPUT_TOKENS)


def estimate_usd(
    scenarios: Sequence[Scenario],
    repeats: int,
    price: Price,
    engine: Engine | None = None,
    skip: Collection[PlayKey] = (),
) -> tuple[int, float]:
    """Calls to make and their worst-case cost of the replies; `skip` plays are reused."""
    played = engine or ENGINES["current"]()
    probe = scenarios[0]
    state = _new_state(probe, fake_clock.FakeClock())
    inputs = played.prompt_inputs(state, None, None, int(fake_clock.START_EPOCH_SECONDS * 1000))
    skeleton_tokens = prompt_tokens(_composer_prompt(probe, played, inputs, [], probe.turns[0]))
    skipped = set(skip)
    calls = sum(
        len(scenario.turns)
        for scenario in scenarios
        for repeat in range(repeats)
        if (scenario.id, repeat) not in skipped
    )
    usd = worst_case_usd(
        price, calls, skeleton_tokens + HISTORY_ALLOWANCE_TOKENS, COMPOSER_OUTPUT_TOKENS
    )
    label_calls, label_usd = _label_estimate(scenarios, repeats, price, played, skipped)
    return calls + label_calls, usd + label_usd


async def run_scenarios(
    generator: Generator,
    scenarios: Sequence[Scenario],
    repeats: int,
    engine: Engine,
    price: Price,
    budget: BudgetTracker,
    concurrency: int = DEFAULT_CONCURRENCY,
    *,
    reuse: Mapping[PlayKey, list[dict[str, Any]]] | None = None,
    switch: StopSwitch | None = None,
    retry: RetryPolicy = DEFAULT_RETRY,
) -> tuple[list[dict[str, Any]], bool]:
    """Every turn record (reused plus new) and whether the cap or a fatal error stopped the run."""
    stop = switch or StopSwitch()
    guarded = ResilientGenerator(generator, retry, stop)
    reused = reuse or {}
    gate = asyncio.Semaphore(concurrency)
    halted = False
    records: list[dict[str, Any]] = []

    async def one(scenario: Scenario, repeat: int) -> None:
        nonlocal halted
        if (scenario.id, repeat) in reused:
            records.extend(reused[(scenario.id, repeat)])
            return
        async with gate:
            if halted:
                return
            try:
                records.extend(await play(guarded, scenario, repeat, engine, price, budget))
            except (BudgetExceededError, FatalProviderError):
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


def _tier_before(record: Mapping[str, Any]) -> int:
    """The tier going into a turn; runs written before it was recorded fall back to the probe."""
    recorded = record.get("tier_before")
    if recorded is not None:
        return int(recorded)
    dims = record["before"]
    return intimacy_tier(dims["trust"], dims["attachment"], dims["irritation"])


def checkpoint_checks(scenario: Scenario, play_records: Sequence[Mapping[str, Any]]) -> list[dict]:
    """Every atomic expectation of one play, judged from the recorded states."""
    by_turn = {(r["speaker"], r["turn"]): r for r in play_records}
    reference = {
        speaker: next(r for r in play_records if r["speaker"] == speaker)
        for speaker in scenario.speakers
    }
    last_tier = {speaker: _tier_before(reference[speaker]) for speaker in scenario.speakers}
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
        if point.recovered:
            checks.append(
                _check(
                    "recovered",
                    "not pulled down",
                    record["family_after"],
                    not pulled_down(record["family_after"]),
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
    """Turns after the rude cluster until the prompt no longer pulls Chisa down.

    The prompt of turn n already carries turn n's own label, so the first turn after the cluster
    is counted as 1 and is the user's reply to it, apology included; no offset is needed.
    """
    if scenario.rude_cluster_end is None:
        return None
    for record in play_records:
        if (
            record["turn"] > scenario.rude_cluster_end
            and not pulled_down(record["family_used"])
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
