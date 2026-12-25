"""The clamp shared by the Resona rules keeps the behaviour of the copies it replaced."""

import math

import pytest

from app.domain.services.resona.bounds import clamp, clamp_magnitude


@pytest.mark.parametrize(
    ("value", "expected"),
    [(-0.5, 0.0), (0.0, 0.0), (0.3, 0.3), (1.0, 1.0), (1.5, 1.0), (math.inf, 1.0)],
)
def test_clamp_defaults_to_the_unit_range_without_rounding(value, expected):
    assert clamp(value) == expected


def test_clamp_takes_explicit_bounds():
    assert clamp(-2.0, -1.0, 3.0) == -1.0
    assert clamp(4.0, -1.0, 3.0) == 3.0
    assert clamp(0.123456789, -1.0, 3.0) == 0.123456789


@pytest.mark.parametrize(("value", "expected"), [(-0.4, -0.2), (-0.1, -0.1), (0.4, 0.2)])
def test_clamp_magnitude_is_symmetric(value, expected):
    assert clamp_magnitude(value, 0.2) == expected


def test_nan_lands_on_the_upper_bound():
    assert clamp(math.nan) == 1.0
    assert clamp_magnitude(math.nan, 0.2) == 0.2


def test_none_is_rejected():
    with pytest.raises(TypeError):
        clamp(None)
