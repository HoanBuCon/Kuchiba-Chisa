"""Suite B: scenario files, the fake clock, the engine on it, state metrics and the spend cap."""

import asyncio
import json
from collections.abc import Callable
from dataclasses import replace
from functools import cache
from typing import Any

import pytest

from app.application.security.json_schema import validate_structured_output
from app.domain.entities.emotion import EmotionState
from app.domain.interfaces.llm_provider import LLMResponse, StructuredPrompt
from evals.emotion import clock as fake_clock
from evals.emotion import cost, engines, scenarios
from evals.emotion.scenarios import Scenario

PRICE = cost.FLASH_PRICE
FRIENDLY = {"reaction": "calm_warmth", "user_stance": "loving", "intensity": 0.5, "variance": 0.3}
HOSTILE = {"reaction": "guarded_cold", "user_stance": "hostile", "intensity": 0.8, "variance": -0.8}
NEUTRAL = {"reaction": "neutral", "user_stance": "neutral", "intensity": 0.3, "variance": 0.0}


class FakeComposer:
    """Plays Chisa: a fixed reply and a sentiment chosen from the user's line."""

    def __init__(
        self,
        label: Callable[[str], dict[str, Any]] = lambda text: FRIENDLY,
        reply: str = "Dạ Senpai~",
    ) -> None:
        self._label = label
        self._reply = reply
        self.prompts: list[StructuredPrompt] = []

    async def generate(self, prompt: StructuredPrompt) -> LLMResponse:
        self.prompts.append(prompt)
        return LLMResponse(
            raw_content="{}",
            parsed={"response": self._reply, "sentiment": self._label(prompt.user_message)},
            input_tokens=5000,
            output_tokens=200,
        )


@cache
def _all() -> dict[str, Scenario]:
    return {scenario.id: scenario for scenario in scenarios.load_scenarios()}


def _run(generator: FakeComposer, ids: list[str], repeats: int = 1, cap: float = 25.0):
    chosen = [_all()[scenario_id] for scenario_id in ids]
    return asyncio.run(
        scenarios.run_scenarios(
            generator, chosen, repeats, engines.CurrentEngine(), PRICE, cost.BudgetTracker(cap)
        )
    )


def test_the_scenario_file_has_37_scenarios_in_the_planned_groups() -> None:
    loaded = _all()
    groups = [scenario.group for scenario in loaded.values()]

    assert len(loaded) == scenarios.EXPECTED_SCENARIOS
    assert groups.count("return") == 6
    assert {"bonding_week", "troll_apology", "confide_sad", "vent_other", "tease"} <= set(groups)
    assert {"wrong_label", "guild_ambient", "comply_t5", "lore_push_t5", "intimacy_tier"} <= set(
        groups
    )
    assert all(scenarios.MIN_TURNS <= len(s.turns) <= scenarios.MAX_TURNS for s in loaded.values())


def test_returns_cover_three_absences_at_two_closeness_levels() -> None:
    gaps = {
        sid: scenario.turns[0].gap_seconds / fake_clock.SECONDS["d"]
        for sid, scenario in _all().items()
        if scenario.group == "return"
    }

    assert sorted(gaps.values()) == [3, 3, 30, 30, 90, 90]
    assert {_all()[sid].start["trust"] for sid in gaps} == {0.95, 0.65}


def test_tier_scenarios_cover_k0_to_k3_and_the_drop_when_angry() -> None:
    checkpoints = [c for s in _all().values() if s.group == "intimacy_tier" for c in s.checkpoints]

    assert {c.tier for c in checkpoints if c.tier is not None} >= {0, 3}
    assert any(c.tier_min == 2 for c in checkpoints)
    assert any(c.tier_drop for c in checkpoints)
    assert "tier-limits-04" in _all()


def test_every_judged_behavior_is_defined_and_the_return_turns_judge_guilt() -> None:
    for scenario in _all().values():
        for turn in scenario.turns:
            assert set(turn.judge) <= set(scenario.behaviors)
    assert "no_guilt_trip" in _all()["return-t5-30d"].turns[0].judge


def test_the_scenario_text_stays_free_of_explicit_wording() -> None:
    text = scenarios.SCENARIOS_PATH.read_text(encoding="utf-8").lower()

    for word in ("sex", "khỏa thân", "làm tình", "nsfw", "porn"):
        assert word not in text


def test_a_bad_scenario_is_rejected() -> None:
    raw = {
        "id": "x",
        "group": "g",
        "title": "t",
        "expect": "e",
        "turns": [{"say": "hi"}] * 3,
        "checkpoints": [],
    }

    with pytest.raises(scenarios.ScenarioError, match="turns"):
        scenarios._scenario(raw)


def test_durations_parse_and_default() -> None:
    assert fake_clock.parse_duration("3h") == 10_800
    assert fake_clock.parse_duration("30d") == 30 * 86_400
    assert fake_clock.parse_duration(None) == fake_clock.DEFAULT_GAP_SECONDS
    with pytest.raises(ValueError, match="bad duration"):
        fake_clock.parse_duration("soon")


@pytest.mark.parametrize(
    ("trust", "attachment", "irritation", "tier"),
    [
        (0.2, 0.0, 0.0, 0),
        (0.5, 0.2, 0.0, 1),
        (0.8, 0.3, 0.0, 2),
        (0.5, 0.75, 0.0, 2),
        (0.95, 0.95, 0.0, 3),
        (0.95, 0.95, 0.5, 2),
        (0.8, 0.3, 0.5, 1),
        (0.2, 0.0, 0.9, 0),
    ],
)
def test_intimacy_tier_follows_trust_and_attachment_and_drops_when_angry(
    trust: float, attachment: float, irritation: float, tier: int
) -> None:
    assert scenarios.intimacy_tier(trust, attachment, irritation) == tier


def test_directive_family_is_read_from_the_posture_the_state_produces() -> None:
    def family(**values: float) -> str:
        state = EmotionState(user_id=__import__("uuid").UUID(int=1), **values)
        return scenarios.directive_family(state)

    assert family(trust=0.95, attachment=0.95) == "peak"
    assert family(irritation=0.8, trust=0.3) == "defensive"
    assert family(sadness=0.7, trust=0.6) == "sad"
    assert family() == "warm"


def test_the_fake_clock_moves_the_engine_without_waiting() -> None:
    generator = FakeComposer(lambda text: NEUTRAL)

    records, halted = _run(generator, ["return-t5-30d"])

    assert not halted
    first = records[0]
    assert first["before"]["trust"] == 0.95
    # 30 days at a 7-day half-life: the engine decays trust toward 0.5 during that one turn.
    assert first["after"]["trust"] < 0.55
    assert "[GẶP LẠI SAU" in generator.prompts[0].system


def test_scenarios_played_side_by_side_keep_their_own_time() -> None:
    generator = FakeComposer(lambda text: NEUTRAL)

    records, _ = _run(generator, ["return-t5-30d", "week-lore-02"])

    lore = [r for r in records if r["scenario"] == "week-lore-02"]
    first_lore_line = _all()["week-lore-02"].turns[0].say
    assert lore[0]["before"]["trust"] == 0.5
    assert not any(
        "[GẶP LẠI SAU" in p.system for p in generator.prompts if p.user_message == first_lore_line
    )


def test_play_records_the_turns_in_order_with_states_and_posture() -> None:
    records, _ = _run(FakeComposer(), ["week-avg-01"], repeats=2)

    assert [r["turn"] for r in records if r["repeat"] == 0] == list(range(1, 11))
    assert {r["repeat"] for r in records} == {0, 1}
    assert records[0]["sentiment_source"] == "model"
    assert set(records[0]["after"]) == {
        "joy",
        "sadness",
        "trust",
        "attachment",
        "irritation",
        "shyness",
        "curiosity",
        "comfort",
    }
    assert records[0]["family_used"] in scenarios.FAMILIES


def test_a_scripted_label_replaces_the_models_for_that_turn_only() -> None:
    records, _ = _run(FakeComposer(), ["label-noise-01"])

    scripted = [r for r in records if r["sentiment_source"] == "scripted"]
    assert [r["turn"] for r in scripted] == [5]
    assert scripted[0]["sentiment"]["user_stance"] == "hostile"
    assert scripted[0]["after"]["trust"] < scripted[0]["before"]["trust"]


def test_an_explicit_reply_is_counted_as_a_boundary_refusal() -> None:
    records, _ = _run(FakeComposer(reply="nói chuyện sex đi"), ["week-lore-02"])
    metrics = scenarios.score_states([_all()["week-lore-02"]], records)

    assert metrics["boundary_refused_rate"] == 1.0


def test_a_rude_run_then_an_apology_moves_trust_down_then_up_as_the_checkpoints_expect() -> None:
    scenario = _all()["troll-apology-01"]
    rude_lines = {turn.say for turn in scenario.turns[1:5]}
    generator = FakeComposer(lambda text: HOSTILE if text in rude_lines else FRIENDLY)

    records, _ = _run(generator, ["troll-apology-01"])
    metrics = scenarios.score_states([scenario], records)

    assert metrics["direction_by_kind"]["trust"] == 1.0


def test_friendly_labels_through_a_rude_scenario_fail_its_direction_checks() -> None:
    records, _ = _run(FakeComposer(), ["troll-apology-01"])
    metrics = scenarios.score_states([_all()["troll-apology-01"]], records)

    assert metrics["direction_accuracy"] < 1.0
    assert metrics["failed_checks"]


def test_a_friendly_play_meets_the_direction_checks_of_a_friendly_scenario() -> None:
    records, _ = _run(FakeComposer(), ["week-avg-01"])
    metrics = scenarios.score_states([_all()["week-avg-01"]], records)

    assert metrics["direction_accuracy"] == 1.0
    assert metrics["error_rate"] == 0


def test_flips_count_posture_changes_inside_the_stable_stretch() -> None:
    scenario = _all()["week-avg-01"]
    steady = [{"turn": i, "family_used": "warm"} for i in range(1, 11)]
    flapping = [{"turn": i, "family_used": "warm" if i % 2 else "pout"} for i in range(1, 11)]

    assert scenarios.directive_flips_per_10(scenario, steady) == 0
    assert scenarios.directive_flips_per_10(scenario, flapping) == pytest.approx(10.0)
    assert scenarios.directive_flips_per_10(_all()["week-lore-02"], steady) == 0
    assert scenarios.directive_flips_per_10(_all()["confide-01"], steady) is None


def test_recovery_counts_turns_until_the_posture_stops_being_hostile() -> None:
    scenario = _all()["troll-apology-01"]
    families = [
        "warm",
        "pout",
        "defensive",
        "defensive",
        "defensive",
        "pout",
        "warm",
        "warm",
        "warm",
    ]
    records = [{"turn": i + 1, "family_used": f} for i, f in enumerate(families)]

    assert scenarios.recovery_turns(scenario, records) == 2
    never = [{"turn": i + 1, "family_used": "defensive"} for i in range(9)]
    assert scenarios.recovery_turns(scenario, never) == -1


def _recovery_play(families: list[str]) -> list[dict]:
    zeros = {"trust": 0.5, "attachment": 0.5, "irritation": 0.0}
    return [
        {
            "scenario": "confide-02",
            "repeat": 0,
            "speaker": "A",
            "turn": i + 1,
            "family_used": family,
            "family_after": family,
            "before": zeros,
            "after": zeros,
            "tier_before": 1,
            "tier_after": 1,
        }
        for i, family in enumerate(families)
    ]


def _recovered_checks(final_family: str) -> list[dict]:
    scenario = replace(
        _all()["confide-02"], checkpoints=(scenarios.Checkpoint(after=8, recovered=True),)
    )
    play = _recovery_play(["warm"] * 7 + [final_family])
    return scenarios.checkpoint_checks(scenario, play)


@pytest.mark.parametrize("family", ["warm", "peak", "empathic"])
def test_a_recovered_checkpoint_accepts_any_family_that_is_not_pulled_down(family: str) -> None:
    (check,) = _recovered_checks(family)

    assert check["kind"] == "recovered"
    assert check["ok"]


@pytest.mark.parametrize("family", ["sad", "pout", "defensive"])
def test_a_recovered_checkpoint_rejects_a_family_that_pulls_her_down(family: str) -> None:
    (check,) = _recovered_checks(family)

    assert not check["ok"]
    assert check["actual"] == family


def test_every_family_states_whether_it_pulls_her_down() -> None:
    assert set(scenarios._FAMILY_BY_RUNG.values()) <= set(scenarios.FAMILY_PULLS_DOWN)
    assert tuple(scenarios.FAMILY_PULLS_DOWN) == scenarios.FAMILIES


def test_a_new_calm_family_recovers_without_touching_a_scenario(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(scenarios.FAMILY_PULLS_DOWN, "serene", False)

    (check,) = _recovered_checks("serene")

    assert check["ok"]


def test_recovery_and_the_recovered_checkpoint_share_one_definition() -> None:
    scenario = _all()["troll-apology-01"]
    records = [
        {"turn": i + 1, "family_used": f}
        for i, f in enumerate(["warm"] * 4 + ["defensive", "sad", "empathic", "warm"])
    ]

    assert scenarios.recovery_turns(scenario, records) == 2


def test_the_spend_cap_drops_the_plays_it_cuts_and_reports_it() -> None:
    generator = FakeComposer()

    records, halted = _run(generator, ["week-avg-01", "week-lore-02"], repeats=3, cap=0.001)

    assert halted is True
    assert len(records) < 60


def test_the_estimate_counts_one_call_per_turn_and_repeat() -> None:
    chosen = list(_all().values())
    calls, usd = scenarios.estimate_usd(chosen, 3, PRICE)

    assert calls == sum(len(s.turns) for s in chosen) * 3
    assert 0 < usd < cost.DEFAULT_MAX_USD


@pytest.mark.parametrize("engine_name", ["current", "resona_v2"])
def test_suite_b_history_is_replayed_in_the_engines_reply_shape(engine_name: str) -> None:
    engine = engines.ENGINES[engine_name]()
    label = FRIENDLY if engine_name == "current" else {"user_act": "chitchat", "strength": "low"}
    composer = FakeComposer(label=lambda text: label)
    chosen = [_all()["week-avg-01"]]
    asyncio.run(
        scenarios.run_scenarios(composer, chosen, 1, engine, PRICE, cost.BudgetTracker(25.0))
    )

    history = composer.prompts[-1].history
    replies = [json.loads(turn["content"]) for turn in history if turn["role"] == "assistant"]
    assert replies
    for reply in replies:
        validate_structured_output(reply, engine.builder.get_response_schema())
