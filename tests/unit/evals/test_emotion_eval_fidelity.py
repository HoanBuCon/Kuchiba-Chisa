"""Suite B fidelity fixes: directive family, companion profile, seeded peaks, judge context."""

import asyncio
import json
from dataclasses import replace
from typing import Any
from uuid import UUID, uuid4

import pytest

from app.application.chat_turns import AdvancedTurnService, TurnRequest
from app.application.turn_appraisal import TurnAppraisal
from app.domain.entities.emotion import EmotionState
from app.domain.interfaces.llm_provider import LLMPurpose, LLMResponse
from app.domain.interfaces.personal_context import PersonalContext
from app.domain.services.emotion_engine import EmotionEngine
from app.domain.services.emotion_labeller import LABELLER_SYSTEM, EmotionLabeller, labeller_prompt
from app.domain.services.knowledge.composer import COMPANION_TRAITS, ComposedAnswer
from app.domain.services.persona_loader import persona_loader
from app.domain.services.resona.posture import Rung
from app.domain.services.resona.turn_update import (
    TurnFlags,
    apply_in_memory,
    appraised_view,
    build_mutation,
    pick_directive,
    read_state,
)
from evals.emotion import clock as fake_clock
from evals.emotion import cost, engines, judge, resume, scenarios
from evals.emotion.scenarios import Scenario
from evals.persona import CHARACTER_RUBRIC, RUBRIC
from tests.unit.test_chat_turns import Flow, Threads

FLAGS = TurnFlags(decay_on_read=True, relationship_on=True, mood_on=True)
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


# --- Suite B labels before it replies, as production does (appraise-before-reply) ---------


class RecordingLLM:
    """Labels every message with `act`, answers every reply, and remembers the order of calls."""

    def __init__(self, act: str = "rude", strength: str = "high") -> None:
        self.label = {"user_act": act, "strength": strength}
        self.prompts: list[Any] = []

    async def generate(self, prompt: Any) -> LLMResponse:
        self.prompts.append(prompt)
        labelling = prompt.purpose is LLMPurpose.EMOTION_LABELLING
        return LLMResponse(
            raw_content="{}",
            parsed=self.label if labelling else {"response": "Dạ~"},
            input_tokens=700,
            output_tokens=20,
        )

    def purposes(self) -> list[LLMPurpose]:
        return [prompt.purpose for prompt in self.prompts]


def _insult_scenario() -> Scenario:
    say = ("Mày ngu quá", "Đồ rác", "Im đi", "Thôi đi", "Chán", "Ừ", "Ờ", "Hừ")
    return Scenario(
        "insult",
        "g",
        "t",
        "e",
        tuple(scenarios.Turn(text, 30.0) for text in say),
        (),
        start={"trust": 0.9, "attachment": 0.8},
    )


def _play_resona(scenario: Scenario, llm: RecordingLLM):
    records, _ = asyncio.run(
        scenarios.run_scenarios(
            llm, [scenario], 1, engines.ResonaV2Engine(), cost.FLASH_PRICE, cost.BudgetTracker(25.0)
        )
    )
    return records


def test_the_label_call_comes_before_the_reply_on_every_turn() -> None:
    llm = RecordingLLM()

    _play_resona(_insult_scenario(), llm)

    pair = [LLMPurpose.EMOTION_LABELLING, LLMPurpose.CHAT_RESPONSE]
    assert llm.purposes() == pair * 8


def test_the_label_prompt_is_production_s_persona_free_labeller() -> None:
    llm = RecordingLLM()

    _play_resona(_insult_scenario(), llm)

    first, second = llm.prompts[0], llm.prompts[2]
    assert first.system == LABELLER_SYSTEM
    assert "Mày ngu quá" in first.user_message
    assert "previous_assistant_turn" not in first.user_message
    assert "previous_assistant_turn" in second.user_message
    assert first.response_schema == labeller_prompt("x").response_schema


def test_the_prompt_already_carries_the_posture_of_the_turns_own_label() -> None:
    records = _play_resona(_insult_scenario(), RecordingLLM("rude", "high"))

    first = records[0]
    assert first["family_used"] == first["family_after"]
    assert first["family_used"] in scenarios.HOSTILE_FAMILIES
    assert records[0]["sentiment"] == {"user_act": "rude", "strength": "high"}


def test_the_harness_prompt_uses_the_production_preview_of_the_label() -> None:
    llm = RecordingLLM("rude", "high")
    scenario = _insult_scenario()
    state = scenarios._new_state(scenario, fake_clock.FakeClock())
    now_ms = int((fake_clock.START_EPOCH_SECONDS + 30.0) * 1000)
    engine = engines.ResonaV2Engine()

    shown = engine.prompt_inputs(state, None, None, now_ms, llm.label, "Mày ngu quá").emotion
    expected = appraised_view(
        EmotionEngine(), state, llm.label, FLAGS, now_ms=now_ms, message="Mày ngu quá"
    )

    assert pick_directive(shown) == pick_directive(expected)
    assert pick_directive(shown) != pick_directive(engine.view(state, now_ms))


def test_a_scripted_label_costs_no_call_and_a_failed_label_leaves_the_state_alone() -> None:
    scripted = Scenario(
        "s",
        "g",
        "t",
        "e",
        tuple(
            scenarios.Turn("hi", 30.0, sentiment={"user_act": "chitchat", "strength": "low"})
            for _ in range(8)
        ),
        (),
    )
    llm = RecordingLLM()

    records = _play_resona(scripted, llm)

    assert set(llm.purposes()) == {LLMPurpose.CHAT_RESPONSE}
    assert {r["sentiment_source"] for r in records} == {"scripted"}
    assert all(r["label_seconds"] is None for r in records)


def test_a_label_that_cannot_be_read_changes_nothing_and_is_marked() -> None:
    class Garbled(RecordingLLM):
        def __init__(self) -> None:
            super().__init__()
            self.label = {"user_act": "flirt"}

    records = _play_resona(_insult_scenario(), Garbled())

    assert {r["sentiment_source"] for r in records} == {"failed"}
    assert all(r["sentiment"] is None for r in records)
    assert records[-1]["after"]["irritation"] <= records[0]["before"]["irritation"] + 1e-9


def test_each_record_carries_the_latency_of_both_calls_and_no_content() -> None:
    records = _play_resona(_insult_scenario(), RecordingLLM())

    assert all(r["label_seconds"] >= 0 and r["reply_seconds"] >= 0 for r in records)
    assert all(r["label_usd"] > 0 for r in records)


def test_the_estimate_adds_one_label_call_per_unscripted_turn() -> None:
    scenario = _insult_scenario()
    price = cost.FLASH_PRICE

    current = scenarios.estimate_usd([scenario], 2, price, engines.CurrentEngine())
    labelled = scenarios.estimate_usd([scenario], 2, price, engines.ResonaV2Engine())

    assert current[0] == 16
    assert labelled[0] == 32
    assert scenarios._label_estimate([scenario], 2, price, engines.ResonaV2Engine(), ())[1] > 0
    assert scenarios._label_estimate([scenario], 2, price, engines.CurrentEngine(), ()) == (0, 0.0)


class _StatefulPersonal:
    """A stored row that the commit moves, read as production reads it."""

    def __init__(self, stored: EmotionState, clock: fake_clock.FakeClock) -> None:
        self.stored = stored
        self.clock = clock

    async def load(self, owner, *, is_guest, question):
        shown = read_state(EmotionEngine(), self.stored, FLAGS, int(self.clock.now * 1000))
        return PersonalContext(shown, stored_emotion=self.stored)

    async def apply_sentiment(self, owner, sentiment, message=None):
        return None

    async def current_emotion(self, owner):
        return self.stored


class _MovingCommit:
    def __init__(self, personal: _StatefulPersonal) -> None:
        self.personal = personal

    async def commit(self, record, owner, sentiment, **kwargs):
        working = replace(self.personal.stored)
        mutation = build_mutation(
            EmotionEngine(),
            working,
            sentiment,
            relationship_on=True,
            mood_on=True,
            appraisal_on=True,
            message=record.question,
            now_ms=int(self.personal.clock.now * 1000),
        )
        self.personal.stored = apply_in_memory(self.personal.stored, mutation, working.updated_at)
        return True


class _LabelsInOrder:
    def __init__(self, acts: list[str]) -> None:
        self._acts = iter(acts)

    async def generate(self, prompt):
        prompt.call_budget.reserve(prompt.purpose.value)
        parsed = {"user_act": next(self._acts), "strength": "high"}
        return LLMResponse(raw_content="{}", parsed=parsed)


class _FamilyComposer:
    def __init__(self) -> None:
        self.seen: list[str] = []

    async def compose_companion(self, question, **context):
        self.seen.append(scenarios.directive_family(context["emotion"]))
        return ComposedAnswer("Dạ.", False)


def _service_families(chain: list[str], says: list[str], stored: EmotionState) -> list[str]:
    clock = fake_clock.FakeClock()
    personal = _StatefulPersonal(stored, clock)
    composer = _FamilyComposer()
    service = AdvancedTurnService(
        Threads(),
        Flow(),
        composer,
        personal=personal,
        commit=_MovingCommit(personal),
        appraisal=TurnAppraisal(
            EmotionLabeller(_LabelsInOrder(chain)), EmotionEngine(), FLAGS, 5.0
        ),
    )

    async def play() -> None:
        with fake_clock.install(), fake_clock.use_clock(clock):
            for say in says:
                clock.advance(30.0)
                request = TurnRequest(owner="u", channel="web", message=say, turn_id=uuid4())
                async for _ in service.run(request):
                    pass

    asyncio.run(play())
    return composer.seen


def test_the_harness_and_the_service_show_the_same_posture_turn_by_turn() -> None:
    chain = ["rude", "rude", "rude", "apology", "apology", "chitchat", "chitchat", "affection"]
    says = [f"Tin nhắn số {n}, anh nói chuyện với em." for n in range(len(chain))]
    start = {"trust": 0.9, "attachment": 0.8}
    stored = EmotionState(
        user_id=UUID(int=1),
        updated_at=int(fake_clock.START_EPOCH_SECONDS * 1000),
        trust_peak=0.9,
        attachment_peak=0.8,
        **start,
    )
    turns = tuple(
        scenarios.Turn(say, 30.0, sentiment={"user_act": act, "strength": "high"})
        for say, act in zip(says, chain, strict=True)
    )
    chain_scenario = Scenario("chain", "g", "t", "e", turns, (), start=start)
    harness = [r["family_used"] for r in _play_resona(chain_scenario, RecordingLLM())]

    assert _service_families(chain, says, stored) == harness
    assert len(set(harness)) > 1
