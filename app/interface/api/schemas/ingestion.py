"""Transport contracts for the curator-only ingestion source registry."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.application.ingestion.source_governance import RegisterIngestionSourceCommand
from app.domain.models.evidence import EvidenceAccess
from app.domain.models.ingestion_source import (
    IngestionSource,
    SourceAccessPolicy,
    SourceStatus,
    SourceTrustTier,
)


class SourceAccessRequest(BaseModel):
    """Requested evidence scope, checked against the verified curator identity."""

    model_config = ConfigDict(extra="forbid")

    scope: Literal["public", "user", "tenant"]
    subject_id: str | None = Field(default=None, min_length=1, max_length=128)
    tenant_id: str | None = Field(default=None, min_length=1, max_length=128)
    channel_id: str | None = Field(default=None, min_length=1, max_length=128)

    def to_domain(self) -> SourceAccessPolicy:
        return SourceAccessPolicy(
            access=EvidenceAccess(
                scope=self.scope,
                subject_id=self.subject_id,
                tenant_id=self.tenant_id,
                channel_id=self.channel_id,
            )
        )


class SourceRegistrationRequest(BaseModel):
    """Content metadata only; source owner and approval actor come from the JWT."""

    model_config = ConfigDict(extra="forbid")

    uri: str = Field(min_length=12, max_length=2_048)
    license_identifier: str = Field(min_length=1, max_length=128)
    access: SourceAccessRequest
    trust_tier: SourceTrustTier
    checksum: str = Field(min_length=64, max_length=64)
    crawl_schedule: str = Field(min_length=9, max_length=256)

    def to_command(self) -> RegisterIngestionSourceCommand:
        return RegisterIngestionSourceCommand(
            uri=self.uri,
            license_identifier=self.license_identifier,
            access_policy=self.access.to_domain(),
            trust_tier=self.trust_tier,
            checksum=self.checksum,
            crawl_schedule=self.crawl_schedule,
        )


class SourceResponse(BaseModel):
    """Curator response without corpus contents or download credentials."""

    model_config = ConfigDict(extra="forbid", from_attributes=True)

    source_id: uuid.UUID
    uri: str
    owner_id: str
    license_identifier: str
    access: SourceAccessRequest
    trust_tier: SourceTrustTier
    checksum: str
    crawl_schedule: str
    status: SourceStatus
    approved_by: str | None
    approved_at: datetime | None

    @classmethod
    def from_source(cls, source: IngestionSource) -> "SourceResponse":
        access = source.access_policy.access
        return cls(
            source_id=source.source_id,
            uri=source.uri,
            owner_id=source.owner_id,
            license_identifier=source.license_identifier,
            access=SourceAccessRequest(
                scope=access.scope,
                subject_id=access.subject_id,
                tenant_id=access.tenant_id,
                channel_id=access.channel_id,
            ),
            trust_tier=source.trust_tier,
            checksum=source.checksum,
            crawl_schedule=source.crawl_schedule,
            status=source.status,
            approved_by=source.approved_by,
            approved_at=source.approved_at,
        )
