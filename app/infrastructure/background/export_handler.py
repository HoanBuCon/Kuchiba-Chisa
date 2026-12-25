"""Builds one account's data export off the request path (data:export_self, REL-004)."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.application.usecases.export_personal_data import ExportPersonalDataUseCase
from app.domain.models.background_job import BackgroundJobType, ClaimedBackgroundJob
from app.infrastructure.background.job_handlers import DurableJobPayloadError
from app.infrastructure.logging.logger import get_logger

log = get_logger(__name__)


class DataExportJobHandler:
    """The job's owner is the account that asked, so the payload names nobody."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        use_case: ExportPersonalDataUseCase,
    ) -> None:
        self._sessions = session_factory
        self._use_case = use_case

    async def handle(self, job: ClaimedBackgroundJob) -> None:
        if job.job_type is not BackgroundJobType.DATA_EXPORT or job.payload_version != 1:
            raise DurableJobPayloadError("job type or payload version mismatch")
        async with self._sessions() as session:
            summary = await self._use_case.execute(session, job.job_id, job.principal_id)
        # Counts only: thread ids in part names and row content stay out of logs (MON-013).
        log.info(
            "data_export.completed",
            export_id=str(job.job_id),
            parts=len(summary.rows),
            rows=sum(summary.rows.values()),
            size_bytes=summary.size_bytes,
        )
