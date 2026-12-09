"""Side-by-side table of the metrics of two emotion runs (before and after a change)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

_SKIPPED_KEYS = {"confusion", "failed_checks", "meets"}


def flatten(metrics: Mapping[str, Any], prefix: str = "") -> dict[str, float]:
    """Numeric leaves by dotted path; tables and lists of cases stay out of the comparison."""
    flat: dict[str, float] = {}
    for key, value in metrics.items():
        if key in _SKIPPED_KEYS:
            continue
        path = f"{prefix}{key}"
        if isinstance(value, Mapping):
            flat.update(flatten(value, f"{path}."))
        elif isinstance(value, int | float) and not isinstance(value, bool):
            flat[path] = float(value)
    return flat


def _cell(value: float | None) -> str:
    return "-" if value is None else f"{value:.3f}"


def compare_sheet(before: Mapping[str, Any], after: Mapping[str, Any]) -> str:
    if before.get("kind") != after.get("kind"):
        raise ValueError("the two runs are not the same kind of suite")
    old, new = flatten(before["metrics"]), flatten(after["metrics"])
    lines = [
        f"# So sánh Bộ {'A' if before['kind'] == 'labels' else 'B'}: trước và sau",
        "",
        "| Số đo | Trước | Sau | Chênh |",
        "|---|---|---|---|",
    ]
    for name in sorted(old.keys() | new.keys()):
        left, right = old.get(name), new.get(name)
        delta = None if left is None or right is None else right - left
        lines.append(f"| {name} | {_cell(left)} | {_cell(right)} | {_cell(delta)} |")
    return "\n".join(lines) + "\n"
