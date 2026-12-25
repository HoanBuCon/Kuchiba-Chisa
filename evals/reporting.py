"""Table cells, gate rows and the JSON plus Markdown pair shared by the eval reports."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path
from typing import TYPE_CHECKING

from evals.gates import GateResult

if TYPE_CHECKING:
    from _typeshed import DataclassInstance


def cell(value: float | None, spec: str = ".2f", missing: str = "n/a") -> str:
    return missing if value is None else format(value, spec)


def table_row(cells: Sequence[str]) -> str:
    return "| " + " | ".join(cells) + " |"


def verdict(gate: GateResult, advisory: str = "-") -> str:
    """A sample too small to block states no outcome, so it can never read as a pass."""
    if not gate.blocking:
        return advisory
    if gate.passed is None:
        return "n/a"
    return "pass" if gate.passed else "FAIL"


def _scope(blocking: bool, sample: str) -> str:
    return "blocking" if blocking else f"advisory (n={sample})"


def floor_gate_row(gate: GateResult, value: str) -> str:
    """For suites whose gates are all lower bounds; the caller picks the precision of `value`."""
    scope = _scope(gate.blocking, str(gate.n_scored))
    return table_row([gate.metric, f">= {gate.floor:.2f}", value, verdict(gate), scope])


def ratio_or_count(value: float | None) -> str:
    """Values above one are counts or milliseconds, so they drop the decimals."""
    return cell(value, ".0f" if value is not None and value > 1 else ".2f")


def _gate_number(gate: GateResult, value: float | None) -> str:
    """Requirement gates mix dollars, milliseconds and ratios, so they print the exact number."""
    if gate.requirement and value is not None:
        return f"{value:.4g}"
    return ratio_or_count(value)


def gate_row(gate: GateResult) -> str:
    """Category-scoped row whose bound may be a floor or a ceiling."""
    sample = f"{gate.n_scored}/{gate.n_expected}" if gate.requirement else f"{gate.n_scored}"
    bound = "≤" if gate.ceiling else "≥"
    name = f"{gate.metric} ({gate.requirement})" if gate.requirement else gate.metric
    return table_row(
        [
            gate.category,
            name,
            f"{bound} {_gate_number(gate, gate.floor)}",
            _gate_number(gate, gate.value),
            verdict(gate),
            _scope(gate.blocking, sample),
        ]
    )


def write_report_pair(
    report: DataclassInstance, markdown: str, directory: Path, stem: str
) -> tuple[Path, Path]:
    """The full record as `<stem>.json` beside its summary as `<stem>.md`."""
    directory.mkdir(parents=True, exist_ok=True)
    json_path, markdown_path = directory / f"{stem}.json", directory / f"{stem}.md"
    json_path.write_text(json.dumps(asdict(report), ensure_ascii=False, indent=2), encoding="utf-8")
    markdown_path.write_text(markdown, encoding="utf-8")
    return json_path, markdown_path
