"""Inline `[n]` markers and the light guard of a free-form lore answer (GRD-001, GRD-006)."""

from __future__ import annotations

from app.domain.services.guardrails.citation_markers import (
    keep_known_markers,
    markers_in,
    number_by_first_appearance,
    renumber,
    settle_marker_position,
)
from app.domain.services.guardrails.natural_answer import guard_natural_answer

SOURCE = "Jinhsi is the Magistrate of Jinzhou and has served for 3 years. Jinzhou is in Huanglong."
QUESTION = "Jinhsi là ai?"


def _guard(answer: str, sources=frozenset({1, 2, 3}), known=(SOURCE, QUESTION)):
    return guard_natural_answer(answer, known_sources=sources, known_text=known)


def test_markers_are_read_in_order_with_repeats() -> None:
    assert markers_in("a [3] b [1] c [3].") == [3, 1, 3]


def test_a_marker_after_the_full_stop_moves_in_front_of_it() -> None:
    assert (
        settle_marker_position("Chisa học ở đây. [2] Còn nữa.") == "Chisa học ở đây [2]. Còn nữa."
    )


def test_a_marker_that_points_at_no_source_is_dropped() -> None:
    assert keep_known_markers("Một [1]. Hai [9].", {1, 2}) == "Một [1]. Hai."


def test_numbers_follow_first_appearance_and_a_repeat_reuses_its_number() -> None:
    numbers = number_by_first_appearance("a [4]. b [2]. c [4].")

    assert numbers == {4: 1, 2: 2}
    assert renumber("a [4]. b [2]. c [4].", numbers) == "a [1]. b [2]. c [1]."


def test_a_free_form_answer_is_kept_and_renumbered_from_one() -> None:
    result = _guard("Dạ, Jinhsi là Magistrate của Jinzhou đó Senpai [3]. Em biết vậy thôi nha [2].")

    assert result is not None
    assert (
        result.text
        == "Dạ, Jinhsi là Magistrate của Jinzhou đó Senpai [1]. Em biết vậy thôi nha [2]."
    )
    assert result.cited == (3, 2)


def test_a_marker_to_an_unknown_source_is_dropped_from_the_answer() -> None:
    result = _guard("Jinhsi là Magistrate [1] và còn nhiều điều nữa [7].")

    assert result is not None
    assert result.text == "Jinhsi là Magistrate [1] và còn nhiều điều nữa."
    assert result.cited == (1,)


def test_a_sentence_with_an_invented_name_is_dropped_and_the_rest_stays() -> None:
    result = _guard("Jinhsi là Magistrate [1]. Cô ấy còn được Zhezhi huấn luyện [1]. Em hết ý rồi.")

    assert result is not None
    assert "Zhezhi" not in result.text
    assert result.text == "Jinhsi là Magistrate [1]. Em hết ý rồi."


def test_a_sentence_with_an_invented_number_is_dropped() -> None:
    result = _guard("Jinhsi làm việc 3 năm [1]. Cô ấy đã làm 17 năm [1].")

    assert result is not None
    assert result.text == "Jinhsi làm việc 3 năm [1]."


def test_a_number_from_the_question_or_conversation_is_not_invented() -> None:
    result = _guard("Em nhớ Senpai hỏi lúc 12 giờ [1].", known=(SOURCE, "12 giờ rồi"))

    assert result is not None and "12" in result.text


def test_a_list_keeps_its_lines_and_drops_only_the_bad_one() -> None:
    answer = (
        "Em kể nha:\n- Jinhsi là Magistrate [1]\n"
        "- Cô ấy cùng Jiyan dẫn quân [2]\n- Jinzhou ở Huanglong [1]"
    )

    result = _guard(answer)

    assert result is not None
    assert result.text == "Em kể nha:\n- Jinhsi là Magistrate [1]\n- Jinzhou ở Huanglong [1]"
    assert result.cited == (1,)


def test_an_answer_with_nothing_left_is_none() -> None:
    assert _guard("Zhezhi sinh năm 1999 [1].") is None
