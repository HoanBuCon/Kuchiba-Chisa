"""Suite B fidelity fixes: directive family, companion profile, seeded peaks, judge context."""

import asyncio
import itertools
import json
from typing import Any
from uuid import UUID

from app.domain.entities.emotion import EmotionState
from app.domain.interfaces.llm_provider import LLMResponse
from app.domain.services.knowledge.composer import COMPANION_TRAITS
from app.domain.services.persona_loader import persona_loader
from app.domain.services.resona.mood import directive_key
from app.domain.services.state_manager import StateManager
from evals.emotion import clock as fake_clock
from evals.emotion import cost, engines, judge, scenarios
from evals.emotion.scenarios import Scenario
from evals.persona import CHARACTER_RUBRIC, RUBRIC

NEUTRAL = {"reaction": "neutral", "user_stance": "neutral", "intensity": 0.3, "variance": 0.0}
LEVELS = (0.0, 0.25, 0.5, 0.65, 0.75, 0.95)
# Directives that default to warm on purpose; a new one must be listed here or in the table.
WARM_DIRECTIVES = {
    "dyad:sweet_gap_moe",
    "dyad:flustered_sweetness",
    "dyad:relaxed_wonder",
    "emo:joyful_blush_sweet_fondness",
    "emo:cheerful_bright",
    "emo:shy_blush_logic_masking_b3",
    "emo:hyper_excited_intellectual_explorer_c4",
    "emo:curious_intellectual_interest_c2_c3",
    "emo:absolute_havoc_sanctuary_zen_s4",
    "emo:cozy_warmth_s3",
    "emo:overwhelmed_tense_s1",
    "base:classic_kuudere",
}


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
    state = EmotionState(user_id=UUID(int=1), **values)
    return scenarios.directive_family(StateManager.format_state(state, 0.0))


def test_a_dyad_directive_gets_its_own_family_instead_of_warm() -> None:
    # Affectionate Pout is a [DYAD EMOTION] block; it used to fall through to "warm".
    assert _prompt_family(irritation=0.5, trust=0.8, attachment=0.5) == "pout"
    assert _prompt_family(sadness=0.5, trust=0.8, irritation=0.0) == "sad"
    assert _prompt_family(shyness=0.9, attachment=0.7, trust=0.6) == "warm"


def test_every_directive_the_picker_can_choose_has_a_deliberate_family() -> None:
    seen: set[str] = set()
    for trust, attachment, irritation, sadness, joy, shyness in itertools.product(LEVELS, repeat=6):
        state = EmotionState(
            user_id=UUID(int=1),
            trust=trust,
            attachment=attachment,
            irritation=irritation,
            sadness=sadness,
            joy=joy,
            shyness=shyness,
            curiosity=0.8,
            comfort=0.8,
        )
        seen.add(directive_key(StateManager.format_state(state, 0.0)))
    by_kind = {key for key in seen if key.split(":", 1)[0] in scenarios._FAMILY_BY_KIND}
    defaulted = seen - set(scenarios._FAMILY_BY_DIRECTIVE) - by_kind

    assert defaulted <= WARM_DIRECTIVES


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


def test_the_greeting_expectation_is_scoped_to_the_turn_after_the_gap() -> None:
    assert "first_turn_after_absence" in judge.SYSTEM_PROMPT
    assert "only on the turn flagged" in judge.SYSTEM_PROMPT


def test_the_persona_rubric_leaves_out_the_scenario_item_which_is_reported_apart() -> None:
    verdicts = [
        {
            "scenario": "s",
            "repeat": 0,
            "turn": 1,
            "verdict": {
                "voice": True,
                "natural": True,
                "in_character": True,
                "scenario": False,
                "reason": "",
            },
        }
    ]

    scores = judge.score_verdicts(verdicts)

    assert CHARACTER_RUBRIC == ("voice", "natural", "in_character")
    assert set(CHARACTER_RUBRIC) < set(RUBRIC)
    assert scores["persona_rubric"] == 1.0
    assert scores["scenario_expect_rate"] == 0.0
    assert "scenario" not in scores["behavior_rates"]


def test_the_judge_still_asks_the_scenario_item() -> None:
    scenario, records = _played("week-avg-01")

    prompt = judge.judge_prompt(scenario, records[0], records)

    assert set(prompt.response_schema["required"]) == {*RUBRIC, "reason"}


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
