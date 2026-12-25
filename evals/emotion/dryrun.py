"""A fake gateway for `--dry-run`: schema-valid random replies, nothing is spent."""

from __future__ import annotations

import random
from typing import Any

from app.domain.interfaces.llm_provider import (
    LLMError,
    LLMFailureClass,
    LLMGatewayError,
    LLMResponse,
    StructuredPrompt,
)
from evals.emotion.cost import prompt_tokens

DRY_RUN_SEED = 20261210
# Typical usage the fake reports, so the budget and estimate code see realistic numbers.
FAKE_CACHED_SHARE = 0.8
FAKE_OUTPUT_TOKENS = 150


def random_value(schema: dict[str, Any], rng: random.Random) -> Any:
    """A value that satisfies `schema` (type, enum, required properties, numeric bounds)."""
    if "enum" in schema:
        return rng.choice(schema["enum"])
    kind = schema.get("type")
    if kind == "object":
        properties = schema.get("properties", {})
        return {name: random_value(spec, rng) for name, spec in properties.items()}
    if kind == "boolean":
        return rng.random() < 0.5
    if kind in ("number", "integer"):
        low, high = schema.get("minimum", 0.0), schema.get("maximum", 1.0)
        value = rng.uniform(low, high)
        return round(value) if kind == "integer" else round(value, 2)
    if kind == "array":
        return [random_value(schema.get("items", {}), rng)]
    return "Dạ Senpai, em nghe đây~"


class SchemaFakeGenerator:
    """Answers from the prompt's own response schema; optionally fails like an empty balance."""

    def __init__(
        self,
        seed: int = DRY_RUN_SEED,
        fail_after: int | None = None,
        failure: LLMFailureClass = LLMFailureClass.BILLING,
    ) -> None:
        self._rng = random.Random(seed)
        self._fail_after = fail_after
        self._failure = failure
        self.calls = 0

    async def generate(self, prompt: StructuredPrompt) -> LLMResponse:
        self.calls += 1
        if self._fail_after is not None and self.calls > self._fail_after:
            raise self._error()
        parsed = random_value(prompt.response_schema, self._rng)
        input_tokens = prompt_tokens(prompt)
        return LLMResponse(
            raw_content="{}",
            parsed=parsed,
            input_tokens=input_tokens,
            cached_input_tokens=int(input_tokens * FAKE_CACHED_SHARE),
            output_tokens=FAKE_OUTPUT_TOKENS,
        )

    def _error(self) -> LLMError:
        return LLMGatewayError("dry-run injected failure", failure_class=self._failure)
