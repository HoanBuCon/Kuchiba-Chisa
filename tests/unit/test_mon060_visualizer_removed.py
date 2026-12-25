"""MON-060: the v1 visualizer, its tracker and its Redis keys are gone."""

from __future__ import annotations

import importlib
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
REMOVED_REDIS_NAMES = ("chisa:pipeline_history", "chisa:pipeline_events")


def test_pipeline_tracker_module_is_gone() -> None:
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("app.infrastructure.logging.pipeline_tracker")


def test_no_runtime_code_writes_the_removed_redis_keys() -> None:
    offenders = [
        str(path.relative_to(REPO_ROOT))
        for root in ("app", "scripts", "evals")
        if (REPO_ROOT / root).is_dir()
        for path in (REPO_ROOT / root).rglob("*.py")
        if any(name in path.read_text(encoding="utf-8") for name in REMOVED_REDIS_NAMES)
    ]
    assert offenders == []
