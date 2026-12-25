"""Erasure of one web account: its memory first, then what only the account owns (P-1)."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.application.usecases.clear_user_memory import ClearUserMemoryUseCase
from app.application.usecases.export_personal_data import ExportFiles
from app.domain.interfaces.account_erasure import AdminAccountErasureError, IAccountErasure
from app.domain.interfaces.repositories import IErasureJobRepository
from app.domain.interfaces.uow import IUnitOfWork
from app.domain.interfaces.vector_store import IVectorStore
from app.shared.logging import get_logger
from app.shared.utils.user_identity import normalize_user_id_str

log = get_logger(__name__)


class EraseAccountUseCase:
    """Every step is safe to repeat, so a retry finishes what an earlier run left."""

    def __init__(
        self,
        uow_factory: Callable[[AsyncSession], IUnitOfWork],
        clear_user_memory: ClearUserMemoryUseCase,
        account_erasure_factory: Callable[[AsyncSession], IAccountErasure],
        erasure_repo_factory: Callable[[AsyncSession], IErasureJobRepository],
        vector_store: IVectorStore,
        export_files: ExportFiles,
    ) -> None:
        self.uow_factory = uow_factory
        self.clear_user_memory = clear_user_memory
        self.account_erasure_factory = account_erasure_factory
        self.erasure_repo_factory = erasure_repo_factory
        self.vector_store = vector_store
        self.export_files = export_files

    async def execute(self, session: AsyncSession, account_id: UUID) -> dict[str, Any]:
        records = self.account_erasure_factory(session)
        if await records.holds_admin_role(account_id):
            raise AdminAccountErasureError("revoke the admin role before erasing the account")

        owner = normalize_user_id_str(str(account_id))
        subject_hash = hashlib.sha256(owner.encode()).hexdigest()
        erasure_repo = self.erasure_repo_factory(session)
        # Read now: the commits below expire the row.
        job_id = (await erasure_repo.create(subject_hash)).id
        results: dict[str, str] = {}
        export_ids: list[UUID] = []
        current_store = "postgres"
        try:
            # Read first: memory erasure deletes the row the export jobs cascade from.
            export_ids = await records.export_ids(account_id)

            current_store = "memory"
            await self._erase_memory(session, owner)
            results["memory"] = "acknowledged"

            current_store = "qdrant_lore"
            await self.vector_store.delete_user_scoped_lore(owner)
            results["qdrant_lore"] = "acknowledged"

            current_store = "postgres"
            async with self.uow_factory(session):
                await records.erase_records(account_id, owner)
            results["postgres"] = "acknowledged"
        except Exception as error:  # noqa: BLE001 - reported as retry_required, like memory erasure
            results["failed_store"] = current_store
            log.warning(
                "Account erasure requires retry",
                subject_hash=subject_hash,
                failed_store=current_store,
                error_type=type(error).__name__,
            )
            await erasure_repo.finish(
                job_id,
                status="RETRY_REQUIRED",
                store_results=results,
                error_code=type(error).__name__,
            )
            self._remove_export_files(export_ids)
            return {"job_id": str(job_id), "status": "retry_required", "stores": results}

        await erasure_repo.finish(job_id, status="COMPLETED", store_results=results)
        self._remove_export_files(export_ids)
        return {"job_id": str(job_id), "status": "completed", "stores": results}

    def _remove_export_files(self, export_ids: list[UUID]) -> None:
        """Runs after the commit; a file left behind still expires with the retention sweep."""
        for export_id in export_ids:
            try:
                self.export_files.remove(export_id)
            except OSError as error:
                log.warning("Export file removal failed", error_type=type(error).__name__)

    async def _erase_memory(self, session: AsyncSession, owner: str) -> None:
        # The memory erasure reports failure instead of raising; this run records it.
        outcome = await self.clear_user_memory.erase_stores(session, owner)
        if not outcome.completed:
            raise RuntimeError("memory erasure is incomplete")
