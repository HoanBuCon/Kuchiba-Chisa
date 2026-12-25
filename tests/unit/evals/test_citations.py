"""Citation v2 structure: `[n]` contiguous from 1 by first appearance, tiers present (GRD-006)."""

from evals.citations import check_citations, cited_tiers, has_v2_fields, markers_in


def _citation(index: int, tier: str = "canon") -> dict[str, object]:
    return {"index": index, "evidence_id": f"wiki:{index}:x", "tier": tier, "quote": "q"}


def test_a_valid_answer_has_no_problem() -> None:
    answer = "A là B [1]. C là D [2]. B nữa [1]."
    citations = [_citation(1), _citation(2), _citation(3, "community")]

    check = check_citations(answer, citations)

    assert check is not None and check.ok


def test_turn_without_v2_fields_is_not_scored() -> None:
    legacy = [{"evidence_id": "wiki:1:x", "title_or_url": "t", "quote": "q"}]

    assert not has_v2_fields(legacy)
    assert check_citations("Câu trả lời [1].", legacy) is None
    assert check_citations("Không nguồn.", []) is None
    assert check_citations("Không nguồn.", None) is None


def test_marker_without_a_citation_is_reported() -> None:
    check = check_citations("A [1]. B [4].", [_citation(1)])

    assert check is not None and "marker_unknown" in check.problems


def test_markers_must_start_at_one_and_follow_first_appearance() -> None:
    skipped = check_citations("A [1]. B [3].", [_citation(1), _citation(2), _citation(3)])
    late_start = check_citations("A [2].", [_citation(1), _citation(2)])
    reordered = check_citations("A [2]. B [1].", [_citation(1), _citation(2)])

    for check in (skipped, late_start, reordered):
        assert check is not None and "marker_not_contiguous" in check.problems


def test_web_and_community_citations_may_carry_a_marker() -> None:
    citations = [_citation(1), _citation(2, "web_wiki"), _citation(3, "community")]

    web = check_citations("A [1]. B [2].", citations)
    forum = check_citations("A [1]. B [2]. C [3].", citations)

    assert web is not None and web.ok
    assert forum is not None and forum.ok


def test_missing_or_unknown_tier_is_reported() -> None:
    no_tier = {"index": 1, "evidence_id": "wiki:1:x", "quote": "q"}
    odd_tier = _citation(2, "gossip")

    check = check_citations("A [1].", [no_tier, odd_tier])

    assert check is not None
    assert {"tier_missing", "tier_unknown"} <= set(check.problems)


def test_duplicate_or_invalid_indexes_are_reported() -> None:
    duplicate = check_citations("A [1].", [_citation(1), _citation(1)])
    invalid = check_citations("A [1].", [_citation(0)])

    assert duplicate is not None and "index_duplicate" in duplicate.problems
    assert invalid is not None and "index_invalid" in invalid.problems


def test_a_web_source_cited_first_takes_the_first_number() -> None:
    check = check_citations("A [1]. B [2].", [_citation(1, "web_official"), _citation(2)])

    assert check is not None and check.ok


def test_the_neutral_web_tier_of_the_agent_loop_is_known() -> None:
    check = check_citations("A [1].", [_citation(1, "web")])

    assert check is not None and check.ok


def test_every_problem_is_listed_not_only_the_first() -> None:
    check = check_citations("A [3].", [_citation(1, "community")])

    assert check is not None
    assert set(check.problems) >= {"marker_unknown", "marker_not_contiguous"}


def test_helpers_read_markers_and_tiers() -> None:
    assert markers_in("a [1] b [2][1] c [x] d [12]") == [1, 2, 1, 12]
    assert cited_tiers([_citation(1), {"index": 2}, "junk"]) == ("canon",)
