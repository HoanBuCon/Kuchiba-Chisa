"""Stop function complexity and file size from growing past their committed baselines (STD-PY-011).

Legacy offenders are recorded and may only shrink; anything new over a limit fails the build.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import subprocess
import sys
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

SCANNED_ROOTS = ("app", "scripts", "evals")
# Tests sit outside the scanned roots; generated modules grow with their data, not by hand.
GENERATED_FILES = frozenset({"app/domain/ingestion/han_viet_data.py"})
MAX_COMPLEXITY = 10
MAX_FILE_LINES = 800
COMPLEXITY_BASELINE = Path(".ci/complexity_baseline.json")
FILE_SIZE_BASELINE = Path(".ci/file_size_baseline.json")
COMPLEXITY_RE = re.compile(r"\((\d+) > \d+\)")


def source_files(root: Path) -> dict[str, Path]:
    files = {
        path.relative_to(root).as_posix(): path
        for top in SCANNED_ROOTS
        for path in (root / top).rglob("*.py")
    }
    return {name: files[name] for name in sorted(files) if name not in GENERATED_FILES}


def _definitions(node: ast.AST, prefix: str = "") -> Iterator[tuple[int, str]]:
    for child in ast.iter_child_nodes(node):
        if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            name = f"{prefix}{child.name}"
            yield child.lineno, name
            yield from _definitions(child, f"{name}.")
        else:
            yield from _definitions(child, prefix)


def qualified_names(source: bytes) -> dict[int, str]:
    """Map each definition line to a name that stays unique and stable when lines move."""
    seen: Counter[str] = Counter()
    names: dict[int, str] = {}
    for line, name in sorted(_definitions(ast.parse(source))):
        seen[name] += 1
        names[line] = name if seen[name] == 1 else f"{name}#{seen[name]}"
    return names


def complex_functions(root: Path) -> dict[str, int]:
    files = source_files(root)
    if not files:
        return {}
    # A noqa comment must not be a way around the ratchet.
    result = subprocess.run(
        [
            sys.executable, "-m", "ruff", "check", "--no-cache", "--ignore-noqa",
            "--output-format=json", "--select", "C901",
            "--config", f"lint.mccabe.max-complexity={MAX_COMPLEXITY}",
            *files,
        ],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode not in {0, 1}:
        raise RuntimeError(f"Ruff failed with exit code {result.returncode}: {result.stderr}")

    names: dict[str, dict[int, str]] = {}
    functions: dict[str, int] = {}
    for finding in json.loads(result.stdout or "[]"):
        filename = Path(finding["filename"]).resolve().relative_to(root.resolve()).as_posix()
        score = COMPLEXITY_RE.search(finding["message"])
        if finding["code"] != "C901" or score is None:
            raise RuntimeError(f"Unexpected Ruff finding in {filename}: {finding['message']}")
        if filename not in names:
            names[filename] = qualified_names(files[filename].read_bytes())
        key = f"{filename}::{names[filename][finding['location']['row']]}"
        functions[key] = int(score.group(1))
    return dict(sorted(functions.items()))


def oversized_files(root: Path) -> dict[str, int]:
    sizes = {name: len(path.read_bytes().splitlines()) for name, path in source_files(root).items()}
    return {name: lines for name, lines in sizes.items() if lines > MAX_FILE_LINES}


def compare(
    current: dict[str, int], baseline: dict[str, int], limit: int
) -> tuple[list[str], list[str]]:
    """Return the regressions that fail the build and the improvements worth recording."""
    failures = [
        f"{key}: {value} (allowed {baseline.get(key, limit)})"
        for key, value in current.items()
        if value > baseline.get(key, limit)
    ]
    improvements = [
        f"{key}: {recorded} -> {current.get(key, f'within {limit}')}"
        for key, recorded in baseline.items()
        if current.get(key, limit) < recorded
    ]
    return failures, improvements


def check(label: str, current: dict[str, int], path: Path, limit: int) -> bool:
    baseline = json.loads(path.read_text(encoding="utf-8"))
    failures, improvements = compare(current, baseline, limit)
    for failure in failures:
        print(f"{label} ratchet: FAIL: {failure}", file=sys.stderr)
    if improvements:
        print(f"{label} ratchet: lower {path.as_posix()} with --write-baseline:")
        print("\n".join(f"  {improvement}" for improvement in improvements))
    if not failures:
        print(f"{label} ratchet: PASS ({len(current)} legacy, baseline {len(baseline)})")
    return not failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write-baseline", action="store_true")
    args = parser.parse_args(argv)

    root = Path.cwd()
    ratchets = (
        ("Complexity", complex_functions(root), COMPLEXITY_BASELINE, MAX_COMPLEXITY),
        ("File size", oversized_files(root), FILE_SIZE_BASELINE, MAX_FILE_LINES),
    )
    if args.write_baseline:
        for label, current, path, _ in ratchets:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(current, indent=2) + "\n", encoding="utf-8", newline="\n")
            print(f"{label} baseline: wrote {len(current)} entries to {path.as_posix()}")
        return 0

    try:
        passed = [check(*ratchet) for ratchet in ratchets]
    except (OSError, json.JSONDecodeError) as exc:
        print(f"Unable to load a ratchet baseline: {exc}", file=sys.stderr)
        return 2
    if all(passed):
        return 0
    print(
        "Split the function or file. Only if it was just moved or renamed, "
        "re-run with --write-baseline and justify the baseline diff in the PR.",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
