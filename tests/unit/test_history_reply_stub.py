"""Past plain-text replies are replayed in the active builder's own reply shape (EMO-002)."""

from __future__ import annotations

import json

import pytest

from app.application.security.json_schema import validate_structured_output
from app.domain.services.context_builder import ContextBuilder
from app.domain.services.persona_v2 import (
    CompanionContextBuilder,
    GroundedContextBuilder,
    LabelledCompanionContextBuilder,
    LabelledGroundedContextBuilder,
    UserActCompanionContextBuilder,
    UserActGroundedContextBuilder,
)

BUILDERS = [
    ContextBuilder,
    CompanionContextBuilder,
    GroundedContextBuilder,
    UserActCompanionContextBuilder,
    UserActGroundedContextBuilder,
    LabelledCompanionContextBuilder,
    LabelledGroundedContextBuilder,
]
HISTORY = [
    {"role": "user", "content": "chào em"},
    {"role": "assistant", "content": "Chào Senpai."},
]


def _assistant_stub(builder: type[ContextBuilder]) -> dict[str, object]:
    formatted = builder._format_history_for_budget(HISTORY)
    return json.loads(formatted[1]["content"])


def test_legacy_builder_stub_is_byte_identical_to_the_old_wrapper() -> None:
    legacy = (
        '{"response": "Chào Senpai.", "sentiment": {"reaction": "calm_warmth", '
        '"user_stance": "neutral", "intensity": 0.3, "variance": 0.0}}'
    )
    assert ContextBuilder._format_history_for_budget(HISTORY)[1]["content"] == legacy


@pytest.mark.parametrize("builder", BUILDERS)
def test_stub_validates_against_the_builders_own_schema(builder: type[ContextBuilder]) -> None:
    validate_structured_output(_assistant_stub(builder), builder.get_response_schema())


def test_user_act_stub_carries_a_neutral_act() -> None:
    expected = {"user_act": "chitchat", "strength": "low"}
    assert _assistant_stub(UserActCompanionContextBuilder)["sentiment"] == expected
    assert _assistant_stub(UserActGroundedContextBuilder)["sentiment"] == expected


def test_separate_labeller_stub_is_response_only() -> None:
    assert _assistant_stub(LabelledCompanionContextBuilder) == {"response": "Chào Senpai."}
    assert _assistant_stub(LabelledGroundedContextBuilder) == {"response": "Chào Senpai."}


def test_user_turns_and_json_assistant_turns_pass_through() -> None:
    raw = '{"response": "x"}'
    history = [{"role": "user", "content": "hi"}, {"role": "assistant", "content": raw}]
    formatted = LabelledCompanionContextBuilder._format_history_for_budget(history)
    assert [turn["content"] for turn in formatted] == ["hi", raw]
