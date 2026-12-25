"""Eval test doubles shared by the eval tests; variants that behave differently stay separate."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from app.domain.interfaces.llm_provider import (
    LLMInvalidResponseError,
    LLMResponse,
    StructuredPrompt,
)
from evals.memory.dataset import Probe
from evals.memory.judge import JudgeVerdict
from tests.support.fakes import ResponseLlm

FRIENDLY = {"reaction": "calm_warmth", "user_stance": "loving", "intensity": 0.5, "variance": 0.3}
NEUTRAL = {"reaction": "neutral", "user_stance": "neutral", "intensity": 0.3, "variance": 0.0}


def sse_body(*events: tuple[str, Any]) -> str:
    return "".join(f"event: {e}\ndata: {json.dumps(d)}\n\n" for e, d in events)


class UsageLlm(ResponseLlm):
    """A `ResponseLlm` that also reports token usage, so a harness has something to charge."""

    def __init__(self, parsed: Any = None, *, input_tokens: int, output_tokens: int) -> None:
        super().__init__(parsed)
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens

    def answer(self, prompt: StructuredPrompt) -> dict[str, Any]:
        return self.parsed

    async def generate(self, prompt: StructuredPrompt) -> LLMResponse:
        self.prompts.append(prompt)
        return LLMResponse(
            raw_content="{}",
            parsed=self.answer(prompt),
            input_tokens=self.input_tokens,
            output_tokens=self.output_tokens,
        )


class FakeComposer(UsageLlm):
    """Plays Chisa: a fixed reply and a sentiment chosen from the user's line."""

    def __init__(
        self,
        label: Callable[[str], dict[str, Any]] = lambda text: FRIENDLY,
        reply: str = "Dạ Senpai~",
    ) -> None:
        super().__init__(input_tokens=5000, output_tokens=200)
        self._label = label
        self._reply = reply

    def answer(self, prompt: StructuredPrompt) -> dict[str, Any]:
        return {"response": self._reply, "sentiment": self._label(prompt.user_message)}


class FakeRubricJudge(UsageLlm):
    """Marks every item true except the ids in `fail`; `broken` makes every reply unreadable."""

    def __init__(self, fail: tuple[str, ...] = (), broken: bool = False) -> None:
        super().__init__(input_tokens=2500, output_tokens=150)
        self.fail = fail
        self.broken = broken

    def answer(self, prompt: StructuredPrompt) -> dict[str, Any]:
        if self.broken:
            raise LLMInvalidResponseError("no json")
        names = [n for n in prompt.response_schema["required"] if n != "reason"]
        verdict: dict[str, Any] = {name: name not in self.fail for name in names}
        verdict["reason"] = "ok"
        return verdict


class FakeLabelGenerator(UsageLlm):
    """Labels each prompt with `outcome`, nested as a reply's sentiment; can raise instead."""

    def __init__(self, outcome: Callable[[StructuredPrompt], dict[str, Any] | Exception]) -> None:
        super().__init__(input_tokens=4000, output_tokens=150)
        self._outcome = outcome

    def answer(self, prompt: StructuredPrompt) -> dict[str, Any]:
        outcome = self._outcome(prompt)
        if isinstance(outcome, Exception):
            raise outcome
        return {"response": "Dạ Senpai~", "sentiment": outcome}


class FakeProbeJudge:
    """A memory probe judge with one fixed verdict; records what it was asked."""

    def __init__(self, passed: bool = True, error: Exception | None = None) -> None:
        self.asked: list[tuple[str, list[tuple[int, str]]]] = []
        self._passed = passed
        self._error = error

    async def verdict(
        self, probe: Probe, earlier: list[tuple[int, str]], answer: str
    ) -> JudgeVerdict:
        self.asked.append((probe.id, list(earlier)))
        if self._error:
            raise self._error
        return JudgeVerdict(self._passed, "reason")
