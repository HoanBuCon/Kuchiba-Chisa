"""Composition root of account deletion, shared by the API, the worker and the operator CLI."""

from __future__ import annotations

from datetime import timedelta
from functools import lru_cache
from pathlib import Path
from typing import cast

from sqlalchemy.ext.asyncio import AsyncSession

from app.application.dependencies import container
from app.application.usecases.erase_account import EraseAccountUseCase
from app.application.usecases.export_personal_data import ExportFiles
from app.application.usecases.request_account_deletion import RequestAccountDeletionUseCase
from app.config.settings import settings
from app.infrastructure.cache.redis.authz_snapshot_cache import RedisAuthzSnapshotCache
from app.infrastructure.cache.redis.redis_service import redis_service
from app.infrastructure.database.repositories.account_erasure import SqlAlchemyAccountErasure
from app.infrastructure.database.repositories.account_repository import (
    SqlAlchemyAccountRepository,
)
from app.infrastructure.database.repositories.erasure_job_repository import ErasureJobRepository
from app.infrastructure.database.uow import UnitOfWork
from app.infrastructure.security.password_hasher import PasswordHasher
from app.infrastructure.vector.qdrant.qdrant_service import qdrant_service


@lru_cache(maxsize=1)
def get_erase_account_use_case() -> EraseAccountUseCase:
    return EraseAccountUseCase(
        uow_factory=UnitOfWork,
        clear_user_memory=container.clear_user_memory_use_case,
        account_erasure_factory=SqlAlchemyAccountErasure,
        erasure_repo_factory=ErasureJobRepository,
        vector_store=qdrant_service,
        export_files=ExportFiles(Path(settings.DATA_EXPORT_DIR)),
    )


@lru_cache(maxsize=1)
def get_request_account_deletion_use_case() -> RequestAccountDeletionUseCase:
    return RequestAccountDeletionUseCase(
        repo_factory=lambda db: SqlAlchemyAccountRepository(cast(AsyncSession, db)),
        account_erasure_factory=lambda db: SqlAlchemyAccountErasure(cast(AsyncSession, db)),
        queue=container.background_job_queue,
        password_hasher=PasswordHasher(),
        authz_cache=RedisAuthzSnapshotCache(redis_service),
        grace=timedelta(days=settings.ACCOUNT_DELETION_GRACE_DAYS),
        worker_lease=timedelta(seconds=settings.WORKER_LEASE_SECONDS),
    )
