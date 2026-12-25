"""STD-AI-005: structured output validation rejects non-finite numbers."""

from __future__ import annotations

import json

import pytest

from app.application.security.json_schema import (
    StructuredOutputValidationError,
    validate_structured_output,
)

_UNBOUNDED = {
    "type": "object",
    "properties": {"score": {"type": "number"}},
    "required": ["score"],
    "additionalProperties": False,
}
_BOUNDED = {
    "type": "object",
    "properties": {"score": {"type": "number", "minimum": 0.0, "maximum": 1.0}},
    "required": ["score"],
    "additionalProperties": False,
}


@pytest.mark.parametrize("literal", ["NaN", "Infinity", "-Infinity"])
@pytest.mark.parametrize("schema", [_UNBOUNDED, _BOUNDED])
def test_json_non_finite_literals_are_rejected(literal: str, schema: dict[str, object]) -> None:
    payload = json.loads(f'{{"score": {literal}}}')

    with pytest.raises(StructuredOutputValidationError, match="not finite"):
        validate_structured_output(payload, schema)


def test_non_finite_numbers_are_rejected_inside_nested_arrays() -> None:
    schema = {
        "type": "object",
        "properties": {"items": {"type": "array", "items": {"type": "number"}}},
        "additionalProperties": False,
    }

    with pytest.raises(StructuredOutputValidationError, match=r"\$\.items\[1\]"):
        validate_structured_output({"items": [0.5, float("nan")]}, schema)


def test_string_forms_of_non_finite_numbers_stay_invalid_for_number_fields() -> None:
    with pytest.raises(StructuredOutputValidationError, match="expected number"):
        validate_structured_output({"score": "NaN"}, _UNBOUNDED)


def test_finite_numbers_still_pass() -> None:
    assert validate_structured_output({"score": 0.25}, _BOUNDED) == {"score": 0.25}
