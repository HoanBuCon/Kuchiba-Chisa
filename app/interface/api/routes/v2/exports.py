"""Self data export: request, status and download for a signed-in web account."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.dependencies import container
from app.application.usecases.export_personal_data import (
    DataExportUseCase,
    ExportFiles,
    ExportLimitError,
    ExportNotFoundError,
    ExportNotReadyError,
    ExportView,
)
from app.config.settings import settings
from app.domain.interfaces.personal_data_export import DataExportState
from app.domain.models.rbac import Permission
from app.infrastructure.database.engine import get_db_session
from app.infrastructure.database.repositories.personal_data_export import PostgresDataExportJobs
from app.interface.api.dependencies.security import require_permission
from app.interface.api.routes.v2.common import (
    WORKLOAD_KIND,
    Writer,
    account_required,
)
from app.shared.utils.user_identity import normalize_user_id

TAG = "Privacy"
router = APIRouter(tags=[TAG])


def export_account(
    principal: Writer,
    _: Annotated[frozenset[Permission], Depends(require_permission(Permission.DATA_EXPORT_SELF))],
) -> UUID:
    """A bot credential carries its member's permissions but never takes their data out."""
    if principal.kind == WORKLOAD_KIND:
        raise account_required()
    return normalize_user_id(principal.subject_id)


def get_data_export_use_case() -> DataExportUseCase:
    return DataExportUseCase(
        queue=container.background_job_queue,
        jobs_factory=PostgresDataExportJobs,
        files=ExportFiles(Path(settings.DATA_EXPORT_DIR)),
        ttl=timedelta(hours=settings.DATA_EXPORT_TTL_HOURS),
    )


Account = Annotated[UUID, Depends(export_account)]
Session = Annotated[AsyncSession, Depends(get_db_session)]
Exports = Annotated[DataExportUseCase, Depends(get_data_export_use_case)]


class DataExportView(BaseModel):
    id: UUID
    status: DataExportState
    created_at: datetime
    expires_at: datetime | None
    size_bytes: int | None


def _export_view(export: ExportView) -> DataExportView:
    return DataExportView(
        id=export.id,
        status=export.state,
        created_at=export.created_at,
        expires_at=export.expires_at,
        size_bytes=export.size_bytes,
    )


@router.post(
    "/me/exports",
    status_code=status.HTTP_202_ACCEPTED,
    responses={status.HTTP_429_TOO_MANY_REQUESTS: {"description": "One export per 24 hours"}},
)
async def create_export(account: Account, session: Session, exports: Exports) -> DataExportView:
    try:
        export = await exports.request(session, account)
    except ExportLimitError as error:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Only one export per 24 hours",
            headers={"Retry-After": str(max(1, int(error.retry_after.total_seconds())))},
        ) from error
    return _export_view(export)


@router.get("/me/exports")
async def list_exports(
    account: Account, session: Session, exports: Exports
) -> list[DataExportView]:
    return [_export_view(export) for export in await exports.list_current(session, account)]


@router.get(
    "/me/exports/{export_id}/download",
    response_class=FileResponse,
    responses={
        status.HTTP_200_OK: {"content": {"application/zip": {}}},
        status.HTTP_404_NOT_FOUND: {"description": "Unknown, expired or another account's export"},
        status.HTTP_409_CONFLICT: {"description": "The export is not ready"},
    },
)
async def download_export(
    export_id: UUID, account: Account, session: Session, exports: Exports
) -> FileResponse:
    try:
        path = await exports.download_path(session, account, export_id)
    except ExportNotFoundError as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Export not found") from error
    except ExportNotReadyError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="Export is not ready") from error
    return FileResponse(
        path,
        media_type="application/zip",
        filename=f"chisa-export-{export_id}.zip",
        headers={"Cache-Control": "no-store"},
    )
