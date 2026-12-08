"""Conflict markers are caught, look-alike Markdown is not."""

from __future__ import annotations

from scripts.ci.check_merge_markers import find_markers, main


def _write(tmp_path, text: str) -> str:
    path = tmp_path / "doc.md"
    path.write_text(text, encoding="utf-8")
    return str(path)


def test_each_conflict_marker_line_is_reported(tmp_path) -> None:
    name = _write(tmp_path, "a\n<<<<<<< HEAD\nours\n=======\ntheirs\n>>>>>>> origin/HBC\n")

    assert find_markers([name]) == [f"{name}:2", f"{name}:4", f"{name}:6"]


def test_markdown_rules_and_long_underlines_are_not_markers(tmp_path) -> None:
    name = _write(tmp_path, "Title\n========\n\n---\n<<<<<<<<< not a marker\n| a | b |\n")

    assert find_markers([name]) == []


def test_binary_files_are_skipped(tmp_path) -> None:
    path = tmp_path / "image.png"
    path.write_bytes(b"\x89PNG\xff\xfe")

    assert find_markers([str(path)]) == []


def test_main_fails_only_when_markers_exist(tmp_path, capsys) -> None:
    clean = _write(tmp_path, "fine\n")
    assert main([clean]) == 0

    broken = tmp_path / "broken.py"
    broken.write_text("x = 1\n=======\n", encoding="utf-8")
    assert main([str(broken)]) == 1
    assert "broken.py:2" in capsys.readouterr().err
