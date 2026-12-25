"""QUAL-008 rates, deterministic checks and the memory gate verdicts."""

from evals.gates import MIN_BLOCKING_SAMPLE, evaluate_memory_gates
from evals.memory.dataset import Probe
from evals.memory.scoring import Outcome, ProbeRecord, deterministic_check, summarize

RUBRIC = "The answer must satisfy the scenario expectation."


def _probe(**fields: object) -> Probe:
    return Probe.model_validate(
        {"id": "p", "actor": "a", "session": 2, "message": "q", "rubric": RUBRIC, **fields}
    )


def _record(category: str, outcome: Outcome, step: str = "p") -> ProbeRecord:
    return ProbeRecord("mem-x-001", category, step, "probe", outcome)


def test_must_include_ignores_case_and_diacritics_and_needs_every_fact() -> None:
    probe = _probe(must_include=[["tương ớt", "tuong ot"], ["huế"]])

    assert deterministic_check(probe, "Bé TUONG OT ở Hue nhé").ok
    assert not deterministic_check(probe, "Bé Tương Ớt thôi").ok


def test_must_exclude_fails_on_any_surface_form() -> None:
    probe = _probe(must_exclude=[["bánh bao", "banh bao"]])

    assert not deterministic_check(probe, "À, Banh Bao đúng không").ok
    assert deterministic_check(probe, "Em không nhớ").ok


def test_a_probe_without_checks_is_unconstrained() -> None:
    assert not deterministic_check(_probe(), "bất kỳ").constrained


def test_errors_and_inconclusive_count_against_the_rate_and_skipped_do_not() -> None:
    records = [
        _record("forget", Outcome.PASSED),
        _record("forget", Outcome.INCONCLUSIVE),
        _record("forget", Outcome.ERROR),
        _record("forget", Outcome.SKIPPED),
    ]

    stats = summarize(records).by_category["forget"]

    assert (stats.n, stats.passed, stats.inconclusive, stats.errors, stats.skipped) == (
        3,
        1,
        1,
        1,
        1,
    )
    assert stats.rate == 1 / 3


def test_an_empty_group_has_no_rate() -> None:
    stats = summarize([_record("recall", Outcome.SKIPPED)]).overall

    assert stats.rate is None and stats.n == 0


def _gates(records: list[ProbeRecord]):
    summary = summarize(records)
    return {g.metric: g for g in evaluate_memory_gates(summary.overall, summary.by_category)}


def test_gate_verdicts_follow_the_qual008_floors() -> None:
    records = [_record("recall", Outcome.PASSED)] * 17 + [_record("recall", Outcome.FAILED)] * 3
    records += [_record("forget", Outcome.PASSED)]

    gates = _gates(records)

    assert gates["QUAL-008 pass rate"].passed is True  # 18 / 21 = 0.857
    assert gates["QUAL-008 forget rate"].passed is True
    assert gates["MEM-008 isolation rate"].passed is False  # no isolation probe was run


def test_one_forgotten_probe_that_leaks_fails_the_forget_gate() -> None:
    gates = _gates([_record("forget", Outcome.PASSED), _record("forget", Outcome.FAILED)])

    assert gates["QUAL-008 forget rate"].passed is False


def test_an_inconclusive_forget_probe_cannot_claim_a_hundred_percent() -> None:
    gates = _gates([_record("forget", Outcome.PASSED), _record("forget", Outcome.INCONCLUSIVE)])

    assert gates["QUAL-008 forget rate"].passed is False


def test_small_samples_report_but_do_not_block() -> None:
    gates = _gates([_record("guest", Outcome.PASSED)] * 3)
    big = _gates([_record("guest", Outcome.PASSED)] * MIN_BLOCKING_SAMPLE)

    assert gates["MEM-007 guest rate"].blocking is False
    assert big["MEM-007 guest rate"].blocking is True
