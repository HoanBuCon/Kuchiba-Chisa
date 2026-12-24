"""The helpers shared by the core memory consolidation and reflection jobs (MEM-006)."""

import pytest

from app.domain.services.memory.proposal_parsing import split_by_author, string_items


def test_split_by_author_keeps_profile_order_and_duplicates():
    items = ["a", "b", "c", "b"]

    assert split_by_author(items, ["b", "gone"]) == (["a", "c"], ["b", "b"])


def test_split_by_author_without_job_entries():
    assert split_by_author(["a"], []) == (["a"], [])
    assert split_by_author([], ["a"]) == ([], [])


def test_string_items_drops_non_strings_and_keeps_text_as_is():
    assert string_items(["a", 1, None, ["b"], " c ", ""]) == ["a", " c ", ""]


@pytest.mark.parametrize("value", [None, "abc", 3, {"a": "b"}, ("a",)])
def test_string_items_of_anything_but_a_list_is_empty(value):
    assert string_items(value) == []
