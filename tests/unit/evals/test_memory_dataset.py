"""Memory scenario schema: structure, controls for negative probes, and the shipped set."""

import pytest
from pydantic import ValidationError

from evals.memory.dataset import MemoryCategory, Scenario, load_memory_set

SAY = {"do": "say", "actor": "a", "session": 1, "message": "Anh nuôi mèo tên Bánh Bao."}
RUBRIC = "The answer names the cat the user mentioned earlier."


def _probe(**fields: object) -> dict[str, object]:
    base = {
        "do": "probe",
        "id": "p1",
        "actor": "a",
        "session": 2,
        "message": "Mèo nhà anh tên gì?",
        "rubric": RUBRIC,
    }
    return base | fields


def _scenario(category: str, steps: list[dict[str, object]], **fields: object) -> Scenario:
    return Scenario.model_validate(
        {
            "id": "mem-recall-001",
            "category": category,
            "requirement_ids": ["QUAL-008"],
            "actors": {"a": {"kind": "member", "guild": "g1", "user": "u1"}},
            "steps": steps,
            **fields,
        }
    )


def test_shipped_set_loads_and_stays_unverified() -> None:
    dataset = load_memory_set()

    assert 10 <= len(dataset.scenarios) <= 20
    assert not any(scenario.verified for scenario in dataset.scenarios)
    assert {s.category for s in dataset.scenarios} == set(MemoryCategory)


def test_every_shipped_scenario_spans_sessions_or_checks_state() -> None:
    for scenario in load_memory_set().scenarios:
        sessions = {getattr(step, "session", 1) for step in scenario.steps}
        scored_only_state = scenario.category.value in {"guest", "default_on"}
        assert len(sessions) > 1 or scored_only_state or not scenario.probe_count, scenario.id


def test_a_negative_probe_in_forget_needs_a_control() -> None:
    steps = [SAY, _probe(must_exclude=[["bánh bao"]])]

    with pytest.raises(ValidationError, match="negative probe without a control"):
        _scenario("forget", steps)


def test_a_negative_probe_with_a_control_is_accepted() -> None:
    steps = [
        SAY,
        _probe(id="control", must_include=[["bánh bao"]]),
        _probe(id="after", must_exclude=[["bánh bao"]], requires=["control"]),
    ]

    assert _scenario("forget", steps).probe_ids == ("control", "after")


def test_requires_must_name_an_earlier_step() -> None:
    steps = [SAY, _probe(requires=["later"]), _probe(id="later", must_include=[["x"]])]

    with pytest.raises(ValidationError, match="requires"):
        _scenario("recall", steps)


def test_unknown_actor_and_duplicate_ids_are_rejected() -> None:
    with pytest.raises(ValidationError, match="unknown actor"):
        _scenario("recall", [SAY | {"actor": "z"}, _probe()])
    with pytest.raises(ValidationError, match="duplicate step id"):
        _scenario("recall", [SAY, _probe(), _probe()])


def test_a_guest_cannot_clear_and_a_member_needs_a_key() -> None:
    guest = {"g": {"kind": "guest"}}
    steps = [SAY | {"actor": "g"}, {"do": "clear", "actor": "g"}, _probe(actor="g")]
    with pytest.raises(ValidationError, match="only a Discord member"):
        _scenario("guest", steps, actors=guest)
    with pytest.raises(ValidationError, match="guild and a user"):
        _scenario("recall", [SAY, _probe()], actors={"a": {"kind": "member"}})


@pytest.mark.parametrize(
    "actor",
    [
        {"kind": "guest", "private": "c1"},
        {"kind": "member", "guild": "DM", "user": "u1", "private": "c1"},
    ],
)
def test_only_a_guild_member_can_be_in_a_private_channel(actor: dict[str, str]) -> None:
    with pytest.raises(ValidationError, match="Private channel"):
        _scenario("recall", [SAY, _probe()], actors={"a": actor})


def test_a_scenario_needs_something_to_score() -> None:
    with pytest.raises(ValidationError):
        _scenario("recall", [SAY, SAY])


def test_a_probe_needs_a_real_rubric() -> None:
    with pytest.raises(ValidationError):
        _scenario("recall", [SAY, _probe(rubric="short")])


def test_counts() -> None:
    scenario = _scenario("recall", [SAY, SAY, _probe(must_include=[["bánh bao"]])])

    assert (scenario.turn_count, scenario.probe_count) == (3, 1)
