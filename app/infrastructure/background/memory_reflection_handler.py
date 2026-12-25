"""Weekly reflection over a member's relationship, run as a durable job (MEM-010).

A scheduler tick queues one job per consenting member and ISO week; the job re-checks consent when
it runs, since the member may have turned memory off in between.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.domain.interfaces.background_jobs import IDurableBackgroundJobQueue
from app.domain.models.background_job import (
    BackgroundJobSubmission,
    BackgroundJobType,
    ClaimedBackgroundJob,
    MemoryReflectionPayload,
)
from app.domain.services.memory_reflection import REFLECTION_WINDOW_SECONDS, MemoryReflector
from app.infrastructure.background.job_handlers import (
    BackgroundTurnSourceReader,
    DurableJobPayloadError,
    payload_uuid,
)
from app.infrastructure.database.models.privacy import UserPrivacyPreferenceModel
from app.infrastructure.database.models.user import User
from app.shared.utils.logger import get_logger

log = get_logger(__name__)

MEMBER_PAGE_SIZE = 200


def iso_week_label(moment: datetime) -> str:
    year, week, _ = moment.isocalendar()
    return f"{year}-W{week:02d}"


def reflection_job(user_id: uuid.UUID, moment: datetime) -> BackgroundJobSubmission:
    """One job per member and ISO week: the queue's unique key makes a second tick a no-op."""
    week = iso_week_label(moment)
    return BackgroundJobSubmission(
        job_type=BackgroundJobType.MEMORY_REFLECTION,
        idempotency_key=f"memory-reflection:{user_id}:{week}",
        payload=MemoryReflectionPayload(user_id, week).as_json(),
        principal_id=user_id,
    )


class MemoryReflectionJobHandler:
    def __init__(
        self,
        consent: BackgroundTurnSourceReader,
        reflector: MemoryReflector,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._consent = consent
        self._reflector = reflector
        self._clock = clock

    async def handle(self, job: ClaimedBackgroundJob) -> None:
        if job.job_type is not BackgroundJobType.MEMORY_REFLECTION:
            raise DurableJobPayloadError("job type mismatch")
        user_id = payload_uuid(job.payload, "user_id")
        if user_id != job.principal_id:
            raise DurableJobPayloadError("job payload scope does not match trusted envelope")
        # Consent may have been withdrawn since the job was queued; that is a skip, not a retry.
        try:
            await self._consent.ensure_consent(user_id)
        except DurableJobPayloadError:
            log.info("Memory reflection skipped: no active consent")
            return
        since = int(self._clock()) - REFLECTION_WINDOW_SECONDS
        if not await self._reflector.reflect(str(user_id), since):
            log.info("Core memory changed during reflection; leaving it for next week")


class MemoryReflectionScheduler:
    """Queues this week's reflection for every member who has long-term memory on."""

    def __init__(
        self,
        session_factory: Callable[[], Any],
        queue: IDurableBackgroundJobQueue,
        *,
        enabled: bool,
        interval_seconds: float,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._sessions = session_factory
        self._queue = queue
        self._enabled = enabled
        self._interval = interval_seconds
        self._clock = clock

    async def enqueue_week(self) -> int:
        """Returns how many members were offered a job; repeats within a week add nothing."""
        if not self._enabled:
            return 0
        moment = self._clock()
        offered = 0
        after: uuid.UUID | None = None
        while True:
            async with self._sessions() as session:
                members = await self._members_after(session, after)
                for member in members:
                    await self._queue.enqueue(session, reflection_job(member, moment))
                await session.commit()
            offered += len(members)
            if len(members) < MEMBER_PAGE_SIZE:
                return offered
            after = members[-1]

    async def run(self, stop: asyncio.Event) -> None:
        """Tick until `stop` is set; a failed tick is retried on the next one."""
        while self._enabled and not stop.is_set():
            try:
                await self.enqueue_week()
            except (SQLAlchemyError, OSError) as error:
                log.warning("Memory reflection was not queued", error_type=type(error).__name__)
            try:
                await asyncio.wait_for(stop.wait(), timeout=self._interval)
            except TimeoutError:
                continue

    @staticmethod
    async def _members_after(session: Any, after: uuid.UUID | None) -> list[uuid.UUID]:
        # A member with no stored choice has memory on by default (MEM-001); guests have no row.
        statement = (
            select(User.id)
            .outerjoin(UserPrivacyPreferenceModel, UserPrivacyPreferenceModel.user_id == User.id)
            .where(
                User.is_active.is_(True),
                (UserPrivacyPreferenceModel.user_id.is_(None))
                | (
                    UserPrivacyPreferenceModel.long_term_memory_enabled.is_(True)
                    & UserPrivacyPreferenceModel.retention_days.is_not(None)
                ),
            )
            .order_by(User.id)
            .limit(MEMBER_PAGE_SIZE)
        )
        if after is not None:
            statement = statement.where(User.id > after)
        return list((await session.scalars(statement)).all())
