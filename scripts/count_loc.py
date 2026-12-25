"""Count source lines per project area with pygount, over git-tracked files only.

Walking the working tree counted agent worktrees under .claude/ (a second copy of the code),
gigabytes of ingestion data and generated reports, which made the totals wrong and the run slow.
"""

import subprocess
import sys
from collections import Counter
from pathlib import Path

from pygount import SourceAnalysis

SOURCE_SUFFIXES = (".py", ".js", ".jsx", ".ts", ".tsx", ".html", ".css", ".sh", ".mako")

# First matching prefix wins, so test folders are matched before their parent area.
AREAS = (
    ("discord/test/", "Tests"),
    ("tests/", "Tests"),
    ("app/", "Core backend (Python)"),
    ("discord/", "Discord bot (Node.js)"),
    ("frontend/", "Web UI (React)"),
    ("alembic_migrations/", "Scripts, migrations, evals"),
    ("scripts/", "Scripts, migrations, evals"),
    ("evals/", "Scripts, migrations, evals"),
)
OTHER = "Other"
REPORT_ORDER = (
    "Core backend (Python)",
    "Discord bot (Node.js)",
    "Web UI (React)",
    "Scripts, migrations, evals",
    "Tests",
    OTHER,
)
COLUMNS = ("files", "code", "comment", "empty")


def tracked_sources(root: Path) -> list[str]:
    listed = subprocess.run(
        ["git", "ls-files"], cwd=root, capture_output=True, text=True, check=True
    ).stdout.splitlines()
    return [path for path in listed if path.endswith(SOURCE_SUFFIXES)]


def area_of(path: str) -> str:
    return next((area for prefix, area in AREAS if path.startswith(prefix)), OTHER)


def count(root: Path) -> dict[str, Counter]:
    totals: dict[str, Counter] = {}
    for path in tracked_sources(root):
        analysis = SourceAnalysis.from_file(str(root / path), "chisa", encoding="utf-8")
        if analysis.state.name == "empty":
            continue
        if analysis.state.name != "analyzed":
            print(f"skipped {path}: {analysis.state.name}", file=sys.stderr)
            continue
        totals.setdefault(area_of(path), Counter()).update(
            files=1,
            code=analysis.code_count,
            comment=analysis.documentation_count,
            empty=analysis.empty_count,
        )
    return totals


def report(totals: dict[str, Counter]) -> None:
    print(f"{'Khu vực':<28}{'File':>7}{'Code':>10}{'Chú thích':>11}{'Dòng trống':>12}{'Tổng':>10}")
    grand = Counter()
    for area in REPORT_ORDER:
        row = totals.get(area)
        if row:
            grand.update(row)
            _print_row(area, row)
    print("-" * 78)
    _print_row("TỔNG", grand)


def _print_row(name: str, row: Counter) -> None:
    lines = row["code"] + row["comment"] + row["empty"]
    files, code, comment, empty = (row[column] for column in COLUMNS)
    print(f"{name:<28}{files:>7,}{code:>10,}{comment:>11,}{empty:>12,}{lines:>10,}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    report(count(Path(__file__).resolve().parents[1]))
