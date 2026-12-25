"""Regression tests for the complexity and file-size ratchets."""

from __future__ import annotations

from pathlib import Path

import pytest

from scripts.ci import check_code_ratchets as ratchets


def _function(name: str, branches: int, indent: str = "") -> str:
    body = "".join(f"{indent}    if x == {i}:\n{indent}        x += 1\n" for i in range(branches))
    return f"{indent}def {name}(x):\n{body}{indent}    return x\n"


def _write(root: Path, name: str, content: str) -> None:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    _write(tmp_path, "app/legacy.py", _function("tangled", 12) + "\n" * 800)
    monkeypatch.chdir(tmp_path)
    assert ratchets.main(["--write-baseline"]) == 0
    return tmp_path


def test_unchanged_legacy_debt_passes(repo: Path) -> None:
    assert ratchets.main([]) == 0


def test_new_complex_function_fails_even_with_noqa(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    noqa = _function("fresh", 11).replace("def fresh(x):", "def fresh(x):  # noqa: C901")
    _write(repo, "app/new.py", noqa)

    assert ratchets.main([]) == 1
    assert "app/new.py::fresh: 12 (allowed 10)" in capsys.readouterr().err


def test_grown_baselined_function_and_file_fail(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _write(repo, "app/legacy.py", _function("tangled", 13) + "\n" * 800)

    assert ratchets.main([]) == 1
    errors = capsys.readouterr().err
    assert "app/legacy.py::tangled: 14 (allowed 13)" in errors
    assert "app/legacy.py: 828 (allowed 826)" in errors


def test_new_oversized_file_fails_but_tests_and_generated_files_do_not(repo: Path) -> None:
    _write(repo, "tests/test_long.py", "\n" * 900)
    _write(repo, next(iter(ratchets.GENERATED_FILES)), "\n" * 900)
    assert ratchets.main([]) == 0

    _write(repo, "scripts/long.py", "\n" * 801)
    assert ratchets.main([]) == 1


def test_shrinking_passes_with_a_hint(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _write(repo, "app/legacy.py", _function("tangled", 10))

    assert ratchets.main([]) == 0
    output = capsys.readouterr().out
    assert "app/legacy.py::tangled: 13 -> 11" in output
    assert "app/legacy.py: 826 -> within 800" in output


def test_same_method_name_in_two_classes_is_tracked_separately(repo: Path) -> None:
    source = "".join(
        f"class {name}:\n{_function('run', 11, '    ')}\n" for name in ("First", "Second")
    )
    _write(repo, "evals/classes.py", source)

    functions = ratchets.complex_functions(repo)

    assert {"evals/classes.py::First.run", "evals/classes.py::Second.run"} <= set(functions)


def test_missing_baseline_is_an_error(repo: Path) -> None:
    (repo / ratchets.FILE_SIZE_BASELINE).unlink()

    assert ratchets.main([]) == 2
