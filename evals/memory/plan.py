"""What a run costs before it starts; token counts are assumptions until a paid trial."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from app.config.settings import settings
from evals.emotion.cost import Price, expected_usd, price_for, worst_case_usd
from evals.memory.dataset import Scenario

# One user turn costs the reply, the RESONA label call, the extraction job and now and then a
# rolling summary or core-memory consolidation; four calls is the generous end of that.
LLM_CALLS_PER_TURN = 4
TURN_INPUT_TOKENS = 4000
TURN_OUTPUT_TOKENS = 300
JUDGE_INPUT_TOKENS = 900
JUDGE_OUTPUT_TOKENS = 150


@dataclass(frozen=True)
class Plan:
    scenarios: int
    turns: int
    probes: int
    judge_calls: int
    per_turn_usd: float
    worst_case_usd: float

    @property
    def expected_usd(self) -> float:
        return expected_usd(self.worst_case_usd)


def turn_price() -> Price:
    return price_for(settings.DEEPSEEK_MODEL)


def per_turn_worst_case(price: Price) -> float:
    return worst_case_usd(price, LLM_CALLS_PER_TURN, TURN_INPUT_TOKENS, TURN_OUTPUT_TOKENS)


def build_plan(scenarios: Sequence[Scenario], *, judged: bool) -> Plan:
    price = turn_price()
    turns = sum(scenario.turn_count for scenario in scenarios)
    probes = sum(scenario.probe_count for scenario in scenarios)
    judge_calls = probes if judged else 0
    judge_cost = worst_case_usd(price, judge_calls, JUDGE_INPUT_TOKENS, JUDGE_OUTPUT_TOKENS)
    return Plan(
        scenarios=len(scenarios),
        turns=turns,
        probes=probes,
        judge_calls=judge_calls,
        per_turn_usd=per_turn_worst_case(price),
        worst_case_usd=turns * per_turn_worst_case(price) + judge_cost,
    )
