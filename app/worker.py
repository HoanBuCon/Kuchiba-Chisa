"""Standalone BE-01 durable worker process."""

from __future__ import annotations

import argparse
import asyncio
import signal
import socket
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Any

from app.account_deletion_wiring import get_erase_account_use_case
from app.application.background.worker import DurableBackgroundWorker
from app.application.dependencies import container
from app.application.security.role_expiry import RoleExpirySweeper
from app.application.usecases.export_personal_data import (
    ExportFiles,
    ExportPersonalDataUseCase,
)
from app.config.settings import settings
from app.domain.interfaces.observability import (
    CounterSignal,
    GaugeSignal,
    TelemetryDimensions,
)
from app.domain.models.background_job import BackgroundJobType
from app.domain.services.community.topic_summarizer import CommunityTopicSummarizer
from app.domain.services.core_memory_consolidator import CoreMemoryConsolidator
from app.domain.services.memory_reflection import MemoryReflector
from app.domain.services.visual_memory_ingestion import VisualMemoryIngestionWorker
from app.infrastructure.background.account_erasure_handler import AccountErasureJobHandler
from app.infrastructure.background.core_memory_consolidation_handler import (
    ConsolidationJobScheduler,
    CoreMemoryConsolidationJobHandler,
)
from app.infrastructure.background.discord_interaction_retention import (
    SWEEP_LABEL as DISCORD_INTERACTION_SWEEP_LABEL,
)
from app.infrastructure.background.discord_interaction_retention import (
    PostgresDiscordInteractionPurger,
)
from app.infrastructure.background.export_handler import DataExportJobHandler
from app.infrastructure.background.export_retention import (
    SWEEP_LABEL as DATA_EXPORT_SWEEP_LABEL,
)
from app.infrastructure.background.export_retention import ExportFilePurger
from app.infrastructure.background.guest_retention import (
    GuestRetentionSweeper,
    PostgresGuestThreadPurger,
)
from app.infrastructure.background.guild_clear_handler import GuildClearJobHandler
from app.infrastructure.background.job_handlers import (
    BackgroundTurnSourceReader,
    CommunityStateJobHandler,
    CommunitySummaryJobHandler,
    MemoryExtractionJobHandler,
    PrivateSummaryCacheJobHandler,
    PrivateSummaryJobHandler,
    UserStateCacheJobHandler,
    VisualMemoryJobHandler,
)
from app.infrastructure.background.llm_thread_summarizer import LlmThreadSummarizer
from app.infrastructure.background.memory_reflection_handler import (
    MemoryReflectionJobHandler,
    MemoryReflectionScheduler,
)
from app.infrastructure.background.thread_memory_handler import (
    ThreadMemoryExtractionJobHandler,
)
from app.infrastructure.background.thread_summary_handler import ThreadSummaryJobHandler
from app.infrastructure.cache.redis.redis_service import redis_service
from app.infrastructure.database.engine import (
    AsyncSessionFactory,
    connect_database,
    disconnect_database,
)
from app.infrastructure.database.repositories.account_repository import (
    SqlAlchemyAccountRepository,
)
from app.infrastructure.database.repositories.core_memory_consolidation_store import (
    PostgresCoreMemoryConsolidationStore,
)
from app.infrastructure.database.repositories.personal_data_export import (
    SqlAlchemyPersonalDataReader,
)
from app.infrastructure.database.repositories.reflection_input_source import (
    PostgresReflectionInputSource,
)
from app.infrastructure.database.repositories.thread_summary_store import (
    PostgresThreadSummaryStore,
)
from app.infrastructure.logging.logger import configure_logging, get_logger
from app.infrastructure.observability import (
    configure_observability,
    operational_telemetry,
    shutdown_observability,
)
from app.infrastructure.observability.heartbeat import run_heartbeat
from app.infrastructure.vector.qdrant.qdrant_service import qdrant_service

log = get_logger(__name__)


def _v1_private_summary_handler(source: BackgroundTurnSourceReader) -> PrivateSummaryJobHandler:
    """Only v1 enqueues PRIVATE_SUMMARY; the engine is resolved lazily and dies with v1 (R6)."""

    async def summarize(*args: Any, **kwargs: Any) -> None:
        await container.chat_engine._unified_auto_summarize(*args, **kwargs)

    return PrivateSummaryJobHandler(source, summarize)


async def run_worker() -> None:
    """Validate dependencies, run bounded work, and drain safely on termination."""
    configure_logging()
    configure_observability(settings)
    await connect_database()
    if not await redis_service.health_check():
        raise RuntimeError("Redis health check failed for durable worker")
    if not await qdrant_service.health_check(require_active_collections=True):
        raise RuntimeError("Qdrant health check failed for durable worker")
    await container.inference_embedder.ensure_compatible(settings.EMBEDDING_DIMENSION)

    source = BackgroundTurnSourceReader(AsyncSessionFactory)
    topic_summarizer = CommunityTopicSummarizer(
        llm=container.llm,
        cache=redis_service,
        state_store=container.community_state_store,
    )
    visual_worker = VisualMemoryIngestionWorker(
        vector_store=qdrant_service,
        embedder=container.embedder,
    )
    consolidation_store = PostgresCoreMemoryConsolidationStore(AsyncSessionFactory)
    export_files = ExportFiles(Path(settings.DATA_EXPORT_DIR))
    worker = DurableBackgroundWorker(
        queue=container.background_job_queue,
        handlers={
            BackgroundJobType.MEMORY_EXTRACTION: MemoryExtractionJobHandler(
                source, container.memory_extractor
            ),
            BackgroundJobType.THREAD_MEMORY_EXTRACTION: ThreadMemoryExtractionJobHandler(
                AsyncSessionFactory,
                source,
                container.memory_extractor,
                ConsolidationJobScheduler(
                    AsyncSessionFactory,
                    container.background_job_queue,
                    consolidation_store,
                ),
            ),
            BackgroundJobType.CORE_MEMORY_CONSOLIDATION: CoreMemoryConsolidationJobHandler(
                source,
                CoreMemoryConsolidator(
                    container.llm,
                    consolidation_store,
                    qdrant_service,
                ),
            ),
            BackgroundJobType.MEMORY_REFLECTION: MemoryReflectionJobHandler(
                source,
                MemoryReflector(
                    container.llm,
                    consolidation_store,
                    PostgresReflectionInputSource(AsyncSessionFactory, qdrant_service),
                ),
            ),
            BackgroundJobType.GUILD_CLEAR: GuildClearJobHandler(
                AsyncSessionFactory,
                container.clear_guild_memory_use_case,
                container.chat_admission_control,
            ),
            BackgroundJobType.DATA_EXPORT: DataExportJobHandler(
                AsyncSessionFactory,
                ExportPersonalDataUseCase(
                    SqlAlchemyPersonalDataReader, export_files, settings.DATA_EXPORT_MAX_BYTES
                ),
            ),
            BackgroundJobType.ACCOUNT_ERASURE: AccountErasureJobHandler(
                AsyncSessionFactory,
                SqlAlchemyAccountRepository,
                get_erase_account_use_case(),
                container.account_email_dispatcher,
            ),
            BackgroundJobType.THREAD_SUMMARY: ThreadSummaryJobHandler(
                AsyncSessionFactory,
                source,
                PostgresThreadSummaryStore(AsyncSessionFactory),
                LlmThreadSummarizer(container.llm),
            ),
            BackgroundJobType.PRIVATE_SUMMARY: _v1_private_summary_handler(source),
            BackgroundJobType.COMMUNITY_SUMMARY: CommunitySummaryJobHandler(
                source, topic_summarizer, container.community_state_store
            ),
            BackgroundJobType.VISUAL_MEMORY: VisualMemoryJobHandler(source, visual_worker),
            BackgroundJobType.USER_STATE_CACHE: UserStateCacheJobHandler(
                AsyncSessionFactory, redis_service
            ),
            BackgroundJobType.PRIVATE_SUMMARY_CACHE: PrivateSummaryCacheJobHandler(
                AsyncSessionFactory, redis_service
            ),
            BackgroundJobType.COMMUNITY_STATE: CommunityStateJobHandler(
                source,
                container.community_state_store,
                topic_summarizer,
            ),
        },
        worker_id=f"{socket.gethostname()}:{id(asyncio.current_task())}",
        concurrency=settings.WORKER_CONCURRENCY,
        lease_seconds=settings.WORKER_LEASE_SECONDS,
        poll_seconds=settings.WORKER_POLL_SECONDS,
        shutdown_grace_seconds=settings.WORKER_SHUTDOWN_GRACE_SECONDS,
        queue_snapshot_interval_seconds=(
            settings.OTEL_WORKER_QUEUE_SNAPSHOT_INTERVAL_SECONDS
        ),
        telemetry=operational_telemetry,
    )
    loop = asyncio.get_running_loop()
    for signal_name in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(signal_name, worker.request_shutdown)
        except (NotImplementedError, RuntimeError):
            signal.signal(signal_name, lambda *_: worker.request_shutdown())

    heartbeat = _start_heartbeat()
    expiry_stop = asyncio.Event()
    expiry = asyncio.create_task(
        RoleExpirySweeper(container.authz_service, AsyncSessionFactory).run(expiry_stop)
    )
    reflection_stop = asyncio.Event()
    reflection = asyncio.create_task(
        MemoryReflectionScheduler(
            AsyncSessionFactory,
            container.background_job_queue,
            enabled=settings.MEMORY_REFLECTION_ENABLED,
            interval_seconds=settings.MEMORY_REFLECTION_CHECK_INTERVAL_SECONDS,
        ).run(reflection_stop)
    )
    guest_retention_stop = asyncio.Event()
    guest_retention = asyncio.create_task(
        GuestRetentionSweeper(
            PostgresGuestThreadPurger(AsyncSessionFactory),
            enabled=settings.GUEST_RETENTION_ENABLED,
            retention_days=settings.GUEST_RETENTION_DAYS,
            interval_seconds=settings.GUEST_RETENTION_INTERVAL_SECONDS,
            batch_size=settings.GUEST_RETENTION_BATCH_SIZE,
            max_batches=settings.GUEST_RETENTION_MAX_BATCHES_PER_SWEEP,
        ).run(guest_retention_stop)
    )
    interaction_retention_stop = asyncio.Event()
    interaction_retention = asyncio.create_task(
        GuestRetentionSweeper(
            PostgresDiscordInteractionPurger(AsyncSessionFactory),
            enabled=settings.DISCORD_INTERACTION_RETENTION_ENABLED,
            retention_days=settings.DISCORD_INTERACTION_RETENTION_DAYS,
            interval_seconds=settings.GUEST_RETENTION_INTERVAL_SECONDS,
            batch_size=settings.GUEST_RETENTION_BATCH_SIZE,
            max_batches=settings.GUEST_RETENTION_MAX_BATCHES_PER_SWEEP,
            label=DISCORD_INTERACTION_SWEEP_LABEL,
        ).run(interaction_retention_stop)
    )
    export_retention_stop = asyncio.Event()
    export_retention = asyncio.create_task(
        GuestRetentionSweeper(
            ExportFilePurger(export_files, timedelta(hours=settings.DATA_EXPORT_TTL_HOURS)),
            enabled=True,
            # The purger owns the hour-grained lifetime.
            retention_days=0,
            interval_seconds=settings.GUEST_RETENTION_INTERVAL_SECONDS,
            batch_size=settings.GUEST_RETENTION_BATCH_SIZE,
            max_batches=settings.GUEST_RETENTION_MAX_BATCHES_PER_SWEEP,
            label=DATA_EXPORT_SWEEP_LABEL,
        ).run(export_retention_stop)
    )
    try:
        await worker.run()
    finally:
        expiry_stop.set()
        await expiry
        reflection_stop.set()
        await reflection
        guest_retention_stop.set()
        await guest_retention
        interaction_retention_stop.set()
        await interaction_retention
        export_retention_stop.set()
        await export_retention
        await _stop_heartbeat(heartbeat)
        await redis_service.disconnect()
        await qdrant_service.disconnect()
        await disconnect_database()
        await container.aclose_http_clients()
        shutdown_observability()
        log.info("Durable background worker stopped")


def _start_heartbeat() -> tuple[asyncio.Event, asyncio.Task[None]] | None:
    if settings.WORKER_HEARTBEAT_URL is None:
        return None
    stop = asyncio.Event()
    task = asyncio.create_task(
        run_heartbeat(
            container.http_client,
            settings.WORKER_HEARTBEAT_URL.get_secret_value(),
            settings.WORKER_HEARTBEAT_INTERVAL_SECONDS,
            stop,
        )
    )
    return stop, task


async def _stop_heartbeat(heartbeat: tuple[asyncio.Event, asyncio.Task[None]] | None) -> None:
    if heartbeat is None:
        return
    stop, task = heartbeat
    stop.set()
    await task


async def replay_dead_letter(job_id: uuid.UUID, actor: str) -> None:
    """Explicit operator action; the durable record retains actor and timestamp."""
    configure_logging()
    configure_observability(settings)
    await connect_database()
    try:
        await container.background_job_queue.replay_dead_letter(
            job_id=job_id,
            actor=actor,
        )
        operational_telemetry.count(
            CounterSignal.WORKER_REPLAYS,
            TelemetryDimensions(status="succeeded"),
        )
        log.info("Dead-letter job scheduled for replay", job_id=str(job_id), actor=actor)
    finally:
        await disconnect_database()
        shutdown_observability()


async def report_queue_status() -> None:
    """Emit content-free queue lag/state for operator monitoring."""
    configure_logging()
    configure_observability(settings)
    await connect_database()
    try:
        snapshot = await container.background_job_queue.snapshot()
        for status, count in snapshot.counts.items():
            operational_telemetry.set_gauge(
                GaugeSignal.WORKER_QUEUE_DEPTH,
                count,
                TelemetryDimensions(status=status.value),
            )
        operational_telemetry.set_gauge(
            GaugeSignal.WORKER_QUEUE_OLDEST_READY_AGE,
            snapshot.oldest_ready_age_seconds or 0.0,
            TelemetryDimensions(),
        )
        log.info(
            "Durable background queue status",
            counts={status.value: count for status, count in snapshot.counts.items()},
            oldest_ready_age_seconds=snapshot.oldest_ready_age_seconds,
            captured_at=snapshot.captured_at.isoformat(),
        )
    finally:
        await disconnect_database()
        shutdown_observability()


def main() -> None:
    parser = argparse.ArgumentParser(description="Kuchiba Chisa durable worker")
    subcommands = parser.add_subparsers(dest="command")
    replay = subcommands.add_parser("replay", help="replay one dead-letter job")
    replay.add_argument("--job-id", type=uuid.UUID, required=True)
    replay.add_argument("--actor", required=True)
    subcommands.add_parser("status", help="report content-free queue lag and state")
    args = parser.parse_args()
    if args.command == "replay":
        asyncio.run(replay_dead_letter(args.job_id, args.actor))
        return
    if args.command == "status":
        asyncio.run(report_queue_status())
        return
    asyncio.run(run_worker())


if __name__ == "__main__":
    main()
