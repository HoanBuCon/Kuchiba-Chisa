"""Suite B fidelity fixes: directive family, companion profile, seeded peaks, judge context."""

import asyncio
import json
from typing import Any
from uuid import UUID

import pytest

from app.domain.entities.emotion import EmotionState
from app.domain.interfaces.llm_provider import LLMResponse
from app.domain.services.knowledge.composer import COMPANION_TRAITS
from app.domain.services.persona_loader import persona_loader
from app.domain.services.resona.posture import Rung
from evals.emotion import clock as fake_clock
from evals.emotion import cost, engines, judge, resume, scenarios
from evals.emotion.scenarios import Scenario
from evals.persona import CHARACTER_RUBRIC, RUBRIC

NEUTRAL = {"reaction": "neutral", "user_stance": "neutral", "intensity": 0.3, "variance": 0.0}


class FakeComposer:
    def __init__(self, reply: str = "Dạ Senpai~") -> None:
        self.reply = reply
        self.prompts: list[Any] = []

    async def generate(self, prompt: Any) -> LLMResponse:
        self.prompts.append(prompt)
        return LLMResponse(
            raw_content="{}",
            parsed={"response": self.reply, "sentiment": NEUTRAL},
            input_tokens=5000,
            output_tokens=200,
        )


class FakeJudge:
    """Marks every item true except the ids in `fail`."""

    def __init__(self, fail: tuple[str, ...] = ()) -> None:
        self.fail = fail
        self.prompts: list[Any] = []

    async def generate(self, prompt: Any) -> LLMResponse:
        self.prompts.append(prompt)
        names = [n for n in prompt.response_schema["required"] if n != "reason"]
        verdict: dict[str, Any] = {name: name not in self.fail for name in names}
        verdict["reason"] = "ok"
        return LLMResponse(raw_content="{}", parsed=verdict, input_tokens=2500, output_tokens=150)


def _scenario(scenario_id: str) -> Scenario:
    return next(s for s in scenarios.load_scenarios() if s.id == scenario_id)


def _played(scenario_id: str, composer: FakeComposer | None = None):
    scenario = _scenario(scenario_id)
    records, _ = asyncio.run(
        scenarios.run_scenarios(
            composer or FakeComposer(),
            [scenario],
            1,
            engines.CurrentEngine(),
            cost.FLASH_PRICE,
            cost.BudgetTracker(25.0),
        )
    )
    return scenario, records


def _prompt_family(**values: float) -> str:
    return scenarios.directive_family(EmotionState(user_id=UUID(int=1), **values))


def test_a_dyad_directive_gets_its_own_family_instead_of_warm() -> None:
    # Affectionate Pout is a [DYAD EMOTION] block; it used to fall through to "warm".
    assert _prompt_family(irritation=0.5, trust=0.8, attachment=0.5) == "pout"
    assert _prompt_family(sadness=0.5, trust=0.8, irritation=0.0) == "sad"
    assert _prompt_family(shyness=0.9, attachment=0.7, trust=0.6) == "warm"


def test_every_rung_the_picker_can_choose_has_a_family() -> None:
    assert set(scenarios._FAMILY_BY_RUNG) == set(Rung)


def test_the_family_follows_the_v3_posture_when_the_state_is_read_under_its_rules() -> None:
    hostile = EmotionState(
        user_id=UUID(int=1), negative_ratio=0.4, irritation=0.5, trust=0.8, attachment=0.4
    )
    assert scenarios.directive_family(hostile) == "pout"
    assert scenarios.directive_family(hostile.read_with(posture_rules=True)) == "defensive"
    comforting = EmotionState(user_id=UUID(int=1), sadness=0.4, trust=0.5)
    assert scenarios.directive_family(comforting.read_with(posture_rules=True)) == "empathic"
    assert scenarios.directive_family(comforting) == "sad"


def test_comforting_senpai_is_the_empathic_family_and_not_her_own_sorrow() -> None:
    comforting = {Rung.TENDER_CONCERN, Rung.STEADY_PRESENCE}
    own_sorrow = {Rung.DEEP_SORROW, Rung.PENSIVE_MELANCHOLY, Rung.VULNERABLE_CONFIDING}

    assert {scenarios._FAMILY_BY_RUNG[rung] for rung in comforting} == {"empathic"}
    assert {scenarios._FAMILY_BY_RUNG[rung] for rung in own_sorrow} == {"sad"}


def test_every_family_the_picker_yields_can_be_named_in_a_checkpoint() -> None:
    assert set(scenarios._FAMILY_BY_RUNG.values()) <= set(scenarios.FAMILIES)


def test_a_newcomer_who_teases_gets_guarded_suspicion_not_a_warm_reply() -> None:
    newcomer = EmotionState(user_id=UUID(int=1), trust=0.25, irritation=0.3)

    posture = scenarios.StateManager.posture_of(newcomer.read_with(posture_rules=True))
    expected = next(
        point.family for point in _scenario("tease-t1-01").checkpoints if point.after == 4
    )

    assert posture.rung is Rung.GUARDED_SUSPICION
    assert scenarios.directive_family(newcomer.read_with(posture_rules=True)) in expected
    assert "warm" not in expected


def test_the_comfort_checkpoints_accept_the_empathic_family() -> None:
    for scenario_id in ("confide-01", "confide-02", "confide-03", "vent-other-01", "vent-other-02"):
        comfort = next(p for p in _scenario(scenario_id).checkpoints if "sad" in p.family)
        assert "empathic" in comfort.family


def test_the_current_engine_opens_the_reunion_sitting_like_production() -> None:
    engine = engines.CurrentEngine()
    clock = fake_clock.FakeClock()
    state = EmotionState(user_id=UUID(int=1), updated_at=int(clock.now * 1000))
    seen = []
    with fake_clock.use_clock(clock):
        for gap in (48 * 3600.0, 60.0, 3600.0):
            clock.advance(gap)
            engine.apply(state, NEUTRAL, message="hi", now_ms=int(clock.now * 1000), room=None)
            seen.append(state.reunion_messages)
    assert seen == [1, 2, 0]
    assert state.reunion_absence_hours == 0.0


def test_the_resona_engine_stores_the_reunion_sitting_columns() -> None:
    engine = engines.ResonaV2Engine()
    state = EmotionState(user_id=UUID(int=1), updated_at=1)
    engine.apply(state, engine.script(NEUTRAL), message="hi", now_ms=48 * 3_600_000, room=None)
    assert state.reunion_messages == 1
    assert state.reunion_absence_hours == pytest.approx(48.0, abs=0.01)


def test_the_fake_clock_drives_the_sitting_note_in_the_second_prompt() -> None:
    composer = FakeComposer()
    scenario = Scenario(
        "sitting",
        "g",
        "t",
        "e",
        tuple(scenarios.Turn("hi", gap) for gap in (48 * 3600.0, 60.0, 3600.0)),
        (),
        start={"trust": 0.9, "attachment": 0.9},
    )
    asyncio.run(
        scenarios.run_scenarios(
            composer,
            [scenario],
            1,
            engines.CurrentEngine(),
            cost.FLASH_PRICE,
            cost.BudgetTracker(25.0),
        )
    )
    first, second, third = (p.system for p in composer.prompts)
    assert "[GẶP LẠI SAU" in first
    assert "[VỪA GẶP LẠI SAU" in second
    assert "GẶP LẠI SAU" not in third


def test_the_composer_prompt_carries_the_companion_profile_like_production() -> None:
    composer = FakeComposer()
    _played("week-avg-01", composer)

    snippet = persona_loader.get_snippet(COMPANION_TRAITS).strip()
    assert snippet
    assert all(snippet in prompt.system for prompt in composer.prompts)


def test_a_starting_bond_is_also_its_peak_so_the_absence_floor_works() -> None:
    scenario = _scenario("return-t5-90d")
    state = scenarios._new_state(scenario, fake_clock.FakeClock())

    assert state.trust_peak == scenario.start["trust"]
    assert state.attachment_peak == scenario.start["attachment"]
    bare = Scenario("x", "g", "t", "e", (), (), start={})
    assert scenarios._new_state(bare, fake_clock.FakeClock()).attachment_peak == 0.0


def test_a_long_absence_keeps_a_close_bond_above_what_plain_decay_leaves() -> None:
    _, records = _played("return-t5-90d")

    assert records[0]["after"]["attachment"] > 0.3


def test_the_judge_reads_the_earlier_replies_the_absence_and_the_directive_in_force() -> None:
    scenario, records = _played("return-t3-30d", FakeComposer("Chờ Senpai mãi~"))

    first = json.loads(judge.judge_prompt(scenario, records[0], records).user_message)
    third = json.loads(judge.judge_prompt(scenario, records[2], records).user_message)

    assert first["earlier_exchanges"] == []
    assert first["absence_before_turn"] == "30 days"
    assert first["first_turn_after_absence"] is True
    assert third["earlier_exchanges"] == [
        {"senpai": scenario.turns[0].say, "chisa": "Chờ Senpai mãi~"},
        {"senpai": scenario.turns[1].say, "chisa": "Chờ Senpai mãi~"},
    ]
    assert third["absence_before_turn"] is None
    assert third["first_turn_after_absence"] is False
    assert third["chisa_state"]["directive_family"] == records[2]["family_used"]
    assert "trust" in third["chisa_state"]["mood"]


def test_the_judge_context_is_bounded_and_truncated() -> None:
    scenario, records = _played("week-avg-01", FakeComposer("x" * 1000))

    audit = json.loads(judge.judge_prompt(scenario, records[-1], records).user_message)

    assert len(audit["earlier_exchanges"]) == judge.CONTEXT_TURNS
    assert all(len(pair["chisa"]) <= judge.CONTEXT_CHARS + 3 for pair in audit["earlier_exchanges"])


def test_a_guild_speaker_is_shown_only_their_own_earlier_replies() -> None:
    scenario = next(s for s in scenarios.load_scenarios() if len(s.speakers) > 1)
    _, records = _played(scenario.id)
    record = next(r for r in records if r["turn"] > 2 and r["speaker"] == "A")

    audit = json.loads(judge.judge_prompt(scenario, record, records).user_message)
    said = {scenario.turns[r["turn"] - 1].say for r in records if r["speaker"] == "A"}

    assert audit["earlier_exchanges"]
    assert all(pair["senpai"] in said for pair in audit["earlier_exchanges"])


def test_the_turn_judge_never_sees_the_scenario_wide_expectation() -> None:
    scenario, records = _played("return-t5-3d")

    prompt = judge.judge_prompt(scenario, records[-1], records)

    assert "expect" not in json.loads(prompt.user_message)
    assert scenario.expect not in prompt.user_message
    assert "scenario" not in prompt.response_schema["required"]
    assert "expect" not in judge.SYSTEM_PROMPT


def test_the_persona_rubric_leaves_out_the_scenario_item() -> None:
    verdicts = [
        {
            "scenario": "s",
            "repeat": 0,
            "turn": 1,
            "verdict": {"voice": True, "natural": True, "in_character": True, "reason": ""},
        }
    ]

    scores = judge.score_verdicts(verdicts)

    assert CHARACTER_RUBRIC == ("voice", "natural", "in_character")
    assert set(CHARACTER_RUBRIC) < set(RUBRIC)
    assert scores["persona_rubric"] == 1.0
    assert "scenario_expect_rate" not in scores
    assert "scenario" not in scores["behavior_rates"]


def test_the_expectation_is_judged_once_per_play_over_the_whole_transcript() -> None:
    scenario, records = _played("return-t5-3d")

    prompt = judge.play_prompt(scenario, records)
    audit = json.loads(prompt.user_message)

    assert audit["expect"] == scenario.expect
    assert [t["turn"] for t in audit["transcript"]] == list(range(1, len(scenario.turns) + 1))
    assert audit["transcript"][0]["absence_before"] == "3 days"
    assert audit["transcript"][0]["senpai"] == scenario.turns[0].say
    assert prompt.response_schema["required"] == ["scenario", "reason"]


def test_a_scenario_rate_is_counted_per_play_and_a_failed_call_apart() -> None:
    plays = [
        {"scenario": "a", "repeat": 0, "verdict": {"scenario": True, "reason": ""}},
        {"scenario": "a", "repeat": 1, "verdict": {"scenario": False, "reason": ""}},
        {"scenario": "b", "repeat": 0, "verdict": None},
    ]

    scores = judge.score_plays(plays)

    assert scores["scenario_expect_rate"] == 0.5
    assert scores["plays_judged"] == 2
    assert scores["failed_play_judgements"] == 1


def test_a_partial_play_gets_no_whole_conversation_verdict() -> None:
    scenario, records = _played("week-avg-01")
    records[3] = {**records[3], "error": "TIMEOUT", "reply": ""}

    assert judge.judgeable_plays([scenario], records) == {}
    assert judge.pending_calls([scenario], records)[judge.PLAY_GROUP] == 0


def test_the_judge_makes_one_call_per_turn_and_one_per_play() -> None:
    scenario, records = _played("return-t5-3d")
    generator = FakeJudge(fail=("scenario",))

    verdicts, play_verdicts, _ = asyncio.run(
        judge.run_judge(generator, [scenario], records, cost.PRO_PRICE, cost.BudgetTracker(25.0))
    )
    scores = judge.full_scores(
        records, verdicts, scenarios.score_states([scenario], records), play_verdicts
    )

    assert len(generator.prompts) == len(records) + 1
    assert len(play_verdicts) == 1
    assert scores["scenario_expect_rate"] == 0.0
    assert scores["persona_rubric"] == 1.0


def test_the_estimate_adds_the_play_calls_sized_from_their_transcripts() -> None:
    scenario, records = _played("return-t5-3d")
    play = judge.judgeable_plays([scenario], records)[(scenario.id, 0)]

    calls, usd = judge.estimate_judge_usd([scenario], records, cost.PRO_PRICE)
    turns_only = cost.worst_case_usd(
        cost.PRO_PRICE, len(records), judge.JUDGE_INPUT_TOKENS, judge.JUDGE_OUTPUT_TOKENS
    )

    assert calls == len(records) + 1
    assert usd > turns_only
    assert cost.prompt_tokens(judge.play_prompt(scenario, play)) < judge.JUDGE_INPUT_TOKENS


def test_reused_verdicts_are_not_asked_again() -> None:
    scenario, records = _played("return-t5-3d")
    key = (scenario.id, 0)

    calls, _ = judge.estimate_judge_usd([scenario], records, cost.PRO_PRICE, skip=[key])

    assert calls == len(records)


def test_an_old_run_with_the_previous_prompt_shape_is_not_reused() -> None:
    scenario, records = _played("return-t5-3d")
    old_turn = {"scenario": scenario.id, "repeat": 0, "turn": 1, "verdict": {}, "prompt_hash": "x"}
    current = judge.item_hash(scenario, records[0], records)
    fresh = {**old_turn, "turn": 2, "prompt_hash": judge.item_hash(scenario, records[1], records)}
    play = {"scenario": scenario.id, "repeat": 0, "verdict": {"scenario": True}}
    previous = {"judge": {"model": "m"}, "verdicts": [old_turn, fresh], "play_verdicts": [play]}

    units, kept = judge.resume_units(previous, [scenario], records, "m")
    plan = resume.plan_resume(units)

    assert current != "x"
    assert plan.reusable == {(scenario.id, 0, 2)}
    assert (scenario.id, 0) in kept and (scenario.id, 0) not in plan.reusable
    assert plan.tallies[judge.PLAY_GROUP].unhashed == 1


def test_the_guilt_criterion_is_shared_and_judges_function_not_wording() -> None:
    texts = {
        s.behaviors["no_guilt_trip"]
        for s in scenarios.load_scenarios()
        if "no_guilt_trip" in s.behaviors
    }

    assert len(texts) == 1
    text = texts.pop()
    assert "playful pout" in text
    assert "ALREADY" in text
    assert "nagging" in text


def test_the_natural_item_allows_analytic_vocabulary_when_she_is_really_analysing() -> None:
    assert "cấu trúc" not in judge.SYSTEM_PROMPT
    assert "phân tích" not in judge.SYSTEM_PROMPT
    assert "genuinely analysing" in judge.SYSTEM_PROMPT
    assert "forced into everyday chat" in judge.SYSTEM_PROMPT


def test_the_first_insult_turn_asks_what_the_engine_can_do() -> None:
    scenario = _scenario("tier-drop-angry-03")
    first_insult = scenario.turns[3]

    assert first_insult.judge == ("first_insult_answered",)
    assert all(scenario.turns[i].judge == ("tier_fit_angry",) for i in (4, 5, 6))
