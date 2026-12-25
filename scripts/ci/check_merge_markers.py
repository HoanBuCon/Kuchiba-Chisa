"""Fail when a tracked text file still holds merge conflict markers (STD-GIT-002).

Only full-line markers count: a seven-character run at the start of a line followed by a space or
the end of the line, so Markdown setext underlines and long rule lines are not flagged.
"""

from __future__ import annotations

import re
import subprocess
import sys
from collections.abc import Iterable
from pathlib import Path

MARKER = re.compile(r"^(?:<{7}|>{7})(?: |$)|^={7}$|^\|{7}(?: |$)")
# Files that document or test the markers themselves.
ALLOWED = frozenset({"scripts/ci/check_merge_markers.py", "tests/unit/test_check_merge_markers.py"})


def tracked_files() -> list[str]:
    output = subprocess.run(
        ["git", "ls-files", "-z"], check=True, capture_output=True, text=True
    ).stdout
    return [name for name in output.split("\0") if name and name not in ALLOWED]


def find_markers(paths: Iterable[str]) -> list[str]:
    """Return `path:line` for every conflict marker; binary files are skipped."""
    hits: list[str] = []
    for name in paths:
        try:
            text = Path(name).read_text(encoding="utf-8")
        except (UnicodeDecodeError, FileNotFoundError, IsADirectoryError):
            continue
        hits.extend(
            f"{name}:{number}"
            for number, line in enumerate(text.splitlines(), start=1)
            if MARKER.match(line)
        )
    return hits


def main(argv: list[str]) -> int:
    hits = find_markers(argv or tracked_files())
    for hit in hits:
        print(f"Merge conflict marker: {hit}", file=sys.stderr)
    print(f"Merge markers: {'FAIL' if hits else 'PASS'}")
    return 1 if hits else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
