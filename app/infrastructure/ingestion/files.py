"""File writes and read errors shared by the ingestion stores."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any


class ArtifactError(ValueError):
    """A stored artifact cannot be trusted, so nothing is read from it."""


def require_schema_version(found: Any, supported: int, artifact: str) -> None:
    """Refuse a layout this code does not know instead of guessing at its fields (ADR-0002)."""
    if found != supported:
        raise ArtifactError(
            f"{artifact} has unsupported schema_version {found!r}; supported: {supported}"
        )


def atomic_write_bytes(path: Path, data: bytes, *, temporary: Path | None = None) -> None:
    """Write beside the target and rename, so a reader never sees a partial file."""
    temporary = temporary or path.with_suffix(".tmp")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary.write_bytes(data)
    os.replace(temporary, path)
