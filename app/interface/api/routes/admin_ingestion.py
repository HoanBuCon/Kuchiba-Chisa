"""RBAC-protected curator APIs for governed ingestion sources."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.ingestion.source_governance import (
    IngestionSourceGovernanceService,
    IngestionSourceNotFoundError,
)
from app.application.security.authorization import AuthorizationError
from app.infrastructure.database.engine import get_db_session
from app.infrastructure.database.repositories.ingestion_source import (
    IngestionSourceAuditRepository,
    IngestionSourceRepository,
)
from app.interface.api.dependencies.security import CurrentPrincipal
from app.interface.api.schemas.ingestion import (
    SourceRegistrationRequest,
    SourceResponse,
)

router = APIRouter(prefix="/admin/ingestion", tags=["admin-ingestion"])


def get_source_governance_service(
    session: AsyncSession = Depends(get_db_session),
) -> IngestionSourceGovernanceService:
    """Compose source governance ports within the request transaction."""
    return IngestionSourceGovernanceService(
        source_repository=IngestionSourceRepository(session),
        audit_repository=IngestionSourceAuditRepository(session),
    )


@router.post("/sources", response_model=SourceResponse, status_code=status.HTTP_201_CREATED)
async def register_source(
    request: SourceRegistrationRequest,
    principal: CurrentPrincipal,
    service: Annotated[IngestionSourceGovernanceService, Depends(get_source_governance_service)],
) -> SourceResponse:
    """Register a source into quarantine under a verified curator identity."""
    try:
        source = await service.register(principal, request.to_command())
    except AuthorizationError as error:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied") from error
    return SourceResponse.from_source(source)


@router.get("/sources/{source_id}", response_model=SourceResponse)
async def get_source(
    source_id: uuid.UUID,
    principal: CurrentPrincipal,
    service: Annotated[IngestionSourceGovernanceService, Depends(get_source_governance_service)],
) -> SourceResponse:
    """Read a source only when the verified curator owns it or has elevated scope."""
    try:
        source = await service.get(principal, source_id)
    except AuthorizationError as error:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied") from error
    except IngestionSourceNotFoundError as error:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source not found") from error
    return SourceResponse.from_source(source)


@router.post("/sources/{source_id}/approve", response_model=SourceResponse)
async def approve_source(
    source_id: uuid.UUID,
    principal: CurrentPrincipal,
    service: Annotated[IngestionSourceGovernanceService, Depends(get_source_governance_service)],
) -> SourceResponse:
    """Approve a reviewed source and persist its status transition audit record."""
    try:
        source = await service.approve(principal, source_id)
    except AuthorizationError as error:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied") from error
    except IngestionSourceNotFoundError as error:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source not found") from error
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Invalid source transition") from error
    return SourceResponse.from_source(source)
