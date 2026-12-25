"""File writes shared by the ingestion stores."""

from __future__ import annotations

import os
from pathlib import Path


def atomic_write_bytes(path: Path, data: bytes, *, temporary: Path | None = None) -> None:
    """Write beside the target and rename, so a reader never sees a partial file."""
    temporary = temporary or path.with_suffix(".tmp")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary.write_bytes(data)
    os.replace(temporary, path)
