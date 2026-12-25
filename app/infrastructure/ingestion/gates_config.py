"""Load the release gate thresholds (`app/config/ingestion/gates.yaml`)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from app.domain.ingestion.release_gates import DataGatePolicy, RetrievalGatePolicy
from app.infrastructure.ingestion.silver.rules import CONFIG_DIR

GATES_FILE = CONFIG_DIR / "gates.yaml"


def _sections(path: Path) -> dict[str, Any]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def load_data_gate_policy(path: Path = GATES_FILE) -> DataGatePolicy:
    return DataGatePolicy(**_sections(path)["data"])


def load_gate_policies(path: Path = GATES_FILE) -> tuple[DataGatePolicy, RetrievalGatePolicy]:
    raw = _sections(path)
    retrieval = dict(raw["retrieval"])
    retrieval["canary_case_ids"] = tuple(retrieval["canary_case_ids"])
    return DataGatePolicy(**raw["data"]), RetrievalGatePolicy(**retrieval)
