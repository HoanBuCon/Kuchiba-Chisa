"""Removes export files past their lifetime; run by the shared retention sweeper."""

from __future__ import annotations

from datetime import datetime, timedelta

from app.application.usecases.export_personal_data import ExportFiles

SWEEP_LABEL = "data_export_files"


class ExportFilePurger:
    """The lifetime is in hours, finer than the sweeper's days, so the purger applies it."""

    def __init__(self, files: ExportFiles, ttl: timedelta) -> None:
        self._files = files
        self._ttl = ttl

    async def purge_batch(self, cutoff: datetime, limit: int) -> int:
        return self._files.purge(cutoff - self._ttl, limit)
