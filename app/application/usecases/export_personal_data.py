"""Self data export as a ZIP of JSON, built off the request path (data:export_self)."""

from __future__ import annotations

import json
import uuid
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import IO, Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.interfaces.background_jobs import IDurableBackgroundJobQueue
from app.domain.interfaces.personal_data_export import (
    DataExportJobView,
    DataExportState,
    IDataExportJobs,
    IPersonalDataReader,
)
from app.domain.models.background_job import BackgroundJobSubmission, BackgroundJobType

SCHEMA_VERSION = 1
EXPORT_INTERVAL = timedelta(hours=24)
EXPORT_MAX_ATTEMPTS = 3
README = """Bản xuất dữ liệu tài khoản Kuchiba Chisa của bạn.

manifest.json: thời điểm tạo, số dòng của từng tệp, các cột và bảng không được xuất kèm lý do.
threads.json: danh sách cuộc trò chuyện; thread_summaries.json: bản tóm tắt của chúng.
threads/<id>.json: các lượt hỏi đáp của từng cuộc trò chuyện.
Mỗi tệp .json còn lại mang tên bảng dữ liệu và chỉ chứa các dòng thuộc về bạn.

Thời gian ghi theo ISO 8601 (UTC). Hãy giữ tệp này ở nơi riêng tư.
"""


class ExportTooLargeError(RuntimeError):
    """The export passed the size cap (`export_too_large`); an operator handles it by hand."""


class ExportLimitError(RuntimeError):
    def __init__(self, retry_after: timedelta) -> None:
        super().__init__("one export per day")
        self.retry_after = retry_after


class ExportNotFoundError(LookupError):
    """No such export, not the caller's, or expired; the three look the same outside."""


class ExportNotReadyError(RuntimeError):
    """The export is still running or has failed."""


class ExportFiles:
    """The export directory: written by the worker, read by the API, emptied by the sweeper."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory

    def path(self, export_id: uuid.UUID) -> Path:
        return self.directory / f"{export_id}.zip"

    def size(self, export_id: uuid.UUID) -> int | None:
        path = self.path(export_id)
        return path.stat().st_size if path.is_file() else None

    def remove(self, export_id: uuid.UUID) -> None:
        """Deletes the archive and any half-written one; already gone is fine."""
        target = self.path(export_id)
        for path in (target, target.with_name(f"{target.name}.tmp")):
            path.unlink(missing_ok=True)

    def purge(self, older_than: datetime, limit: int) -> int:
        """Removes up to `limit` files, partial ones included, last written before the cutoff."""
        cutoff = older_than.timestamp()
        expired = [p for p in self.directory.glob("*.zip*") if p.stat().st_mtime < cutoff]
        for path in expired[:limit]:
            path.unlink(missing_ok=True)
        return len(expired[:limit])


@dataclass(frozen=True)
class ExportSummary:
    rows: dict[str, int]
    size_bytes: int


class ExportPersonalDataUseCase:
    def __init__(
        self,
        reader_factory: Callable[[AsyncSession], IPersonalDataReader],
        files: ExportFiles,
        max_bytes: int,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._reader_factory = reader_factory
        self._files = files
        self._max_bytes = max_bytes
        self._clock = clock

    async def execute(
        self, session: AsyncSession, export_id: uuid.UUID, account_id: uuid.UUID
    ) -> ExportSummary:
        """Writes the archive under a temporary name, so a download never sees half of it."""
        target = self._files.path(export_id)
        partial = target.with_name(f"{target.name}.tmp")
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            rows = await self._write(partial, self._reader_factory(session), account_id)
            partial.replace(target)
        finally:
            partial.unlink(missing_ok=True)
        return ExportSummary(rows, target.stat().st_size)

    async def _write(
        self, path: Path, reader: IPersonalDataReader, account_id: uuid.UUID
    ) -> dict[str, int]:
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
            writer = _PartWriter(archive, self._max_bytes)
            try:
                async for page in reader.pages(account_id):
                    writer.add(page.part, page.rows)
            finally:
                writer.close()
            manifest = {
                "schema_version": SCHEMA_VERSION,
                "generated_at": _to_json(self._clock()),
                "parts": [{"file": f"{p}.json", "rows": n} for p, n in writer.rows.items()],
                "excluded": reader.exclusions(),
            }
            archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
            archive.writestr("README.txt", README)
        return writer.rows


class _PartWriter:
    """Streams each part into one JSON array, holding only the current page in memory."""

    def __init__(self, archive: zipfile.ZipFile, max_bytes: int) -> None:
        self._archive = archive
        self._max_bytes = max_bytes
        self._written = 0
        self._member: IO[bytes] | None = None
        self._part = ""
        self.rows: dict[str, int] = {}

    def add(self, part: str, rows: list[dict[str, Any]]) -> None:
        if part != self._part or self._member is None:
            self.close()
            self._part = part
            self.rows[part] = 0
            self._member = self._archive.open(f"{part}.json", "w")
            self._write("[")
        for row in rows:
            separator = ",\n" if self.rows[part] else "\n"
            self._write(separator + json.dumps(row, ensure_ascii=False, default=_to_json))
            self.rows[part] += 1

    def close(self) -> None:
        if self._member is None:
            return
        self._member.write(b"\n]\n")
        self._member.close()
        self._member = None

    def _write(self, text: str) -> None:
        data = text.encode("utf-8")
        self._written += len(data)
        if self._written > self._max_bytes:
            raise ExportTooLargeError(f"export passed {self._max_bytes} bytes")
        assert self._member is not None
        self._member.write(data)


def _to_json(value: Any) -> str:
    if isinstance(value, datetime):
        # Legacy tables store naive UTC.
        aware = value if value.tzinfo else value.replace(tzinfo=UTC)
        return aware.astimezone(UTC).isoformat().replace("+00:00", "Z")
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


@dataclass(frozen=True)
class ExportView:
    id: uuid.UUID
    state: DataExportState
    created_at: datetime
    expires_at: datetime | None
    size_bytes: int | None


class DataExportUseCase:
    """Requests, lists and hands out one account's exports; the job row is the export record."""

    def __init__(
        self,
        queue: IDurableBackgroundJobQueue,
        jobs_factory: Callable[[AsyncSession], IDataExportJobs],
        files: ExportFiles,
        ttl: timedelta,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._queue = queue
        self._jobs_factory = jobs_factory
        self._files = files
        self._ttl = ttl
        self._clock = clock

    async def request(self, session: AsyncSession, account_id: uuid.UUID) -> ExportView:
        """One export a day; a repeated request joins the one still running."""
        jobs = self._jobs_factory(session)
        await jobs.lock(account_id)
        now = self._clock()
        recent = await jobs.recent(account_id, now - EXPORT_INTERVAL)
        if recent and recent[0].state is DataExportState.RUNNING:
            return self._view(recent[0])
        if recent:
            raise ExportLimitError(recent[0].created_at + EXPORT_INTERVAL - now)
        await jobs.ensure_owner(account_id)
        export_id = await self._queue.enqueue(
            session,
            BackgroundJobSubmission(
                job_type=BackgroundJobType.DATA_EXPORT,
                idempotency_key=f"data-export:{uuid.uuid4().hex}",
                payload={},
                principal_id=account_id,
                max_attempts=EXPORT_MAX_ATTEMPTS,
            ),
        )
        return ExportView(export_id, DataExportState.RUNNING, now, None, None)

    async def list_current(self, session: AsyncSession, account_id: uuid.UUID) -> list[ExportView]:
        # A job finishes after it was requested, so look back past the lifetime of the file.
        since = self._clock() - self._ttl - EXPORT_INTERVAL
        jobs = await self._jobs_factory(session).recent(account_id, since)
        return [self._view(job) for job in jobs if not self._expired(job)]

    async def download_path(
        self, session: AsyncSession, account_id: uuid.UUID, export_id: uuid.UUID
    ) -> Path:
        job = await self._jobs_factory(session).get(account_id, export_id)
        if job is None or self._expired(job):
            raise ExportNotFoundError
        if job.state is not DataExportState.READY:
            raise ExportNotReadyError
        path = self._files.path(export_id)
        if not path.is_file():
            raise ExportNotFoundError
        return path

    def _expires_at(self, job: DataExportJobView) -> datetime | None:
        return job.completed_at + self._ttl if job.completed_at else None

    def _expired(self, job: DataExportJobView) -> bool:
        expires_at = self._expires_at(job)
        return expires_at is not None and expires_at <= self._clock()

    def _view(self, job: DataExportJobView) -> ExportView:
        size = self._files.size(job.id) if job.state is DataExportState.READY else None
        return ExportView(job.id, job.state, job.created_at, self._expires_at(job), size)
