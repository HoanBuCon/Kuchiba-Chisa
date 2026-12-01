"""Admin API to read, verify and export the append-only audit log (SEC-ADM-007, SEC-ADM-011)."""

from __future__ import annotations

import csv
import io
import json
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import AwareDatetime, BaseModel

from app.application.dependencies import get_admin_audit_log
from app.domain.interfaces.audit import AuditQuery, IAdminAuditLog
from app.domain.models.rbac import Permission
from app.domain.services.audit_chain import AuditRecord, ChainVerification
from app.interface.api.dependencies.security import (
    AdminPrincipal,
    DbSession,
    require_admin_permission,
    require_step_up_mfa,
)

router = APIRouter(prefix="/admin/audit", tags=["Admin audit"])

AuditLogDep = Annotated[IAdminAuditLog, Depends(get_admin_audit_log)]
DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 200
MAX_EXPORT_ROWS = 50_000
MAX_REASON_CHARS = 1000
UNPROCESSABLE = 422
CSV_COLUMNS = (
    "seq",
    "created_at",
    "actor",
    "action",
    "target",
    "reason",
    "request_id",
    "detail",
    "prev_hash",
    "hash",
)
# A spreadsheet runs a cell starting with one of these as a formula.
CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


class AuditEventView(BaseModel):
    seq: int
    created_at: datetime
    actor: str
    action: str
    target: str
    reason: str
    request_id: str | None
    detail: dict[str, Any]
    prev_hash: str
    hash: str

    @classmethod
    def of(cls, record: AuditRecord) -> AuditEventView:
        return cls(**asdict(record))


class AuditPage(BaseModel):
    items: list[AuditEventView]
    next_cursor: int | None


class ChainVerificationView(BaseModel):
    checked: int
    intact: bool
    first_broken_seq: int | None

    @classmethod
    def of(cls, result: ChainVerification) -> ChainVerificationView:
        return cls(
            checked=result.checked,
            intact=result.intact,
            first_broken_seq=result.first_broken_seq,
        )


def _filters(
    action: Annotated[str | None, Query(max_length=32)] = None,
    actor: Annotated[str | None, Query(max_length=64)] = None,
    target: Annotated[str | None, Query(max_length=128)] = None,
    since: AwareDatetime | None = None,
    until: AwareDatetime | None = None,
) -> AuditQuery:
    return AuditQuery(action=action, actor=actor, target=target, since=since, until=until)


Filters = Annotated[AuditQuery, Depends(_filters)]


@router.get("", dependencies=[Depends(require_admin_permission(Permission.AUDIT_READ))])
async def list_audit_events(
    filters: Filters,
    log: AuditLogDep,
    session: DbSession,
    after_seq: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
) -> AuditPage:
    rows = await log.list_page(session, filters, after_seq, limit + 1)
    page = rows[:limit]
    return AuditPage(
        items=[AuditEventView.of(row) for row in page],
        next_cursor=page[-1].seq if len(rows) > limit else None,
    )


@router.get("/verify", dependencies=[Depends(require_admin_permission(Permission.AUDIT_READ))])
async def verify_audit_chain(log: AuditLogDep, session: DbSession) -> ChainVerificationView:
    return ChainVerificationView.of(await log.verify(session))


@router.get(
    "/export",
    dependencies=[
        Depends(require_admin_permission(Permission.AUDIT_EXPORT)),
        Depends(require_step_up_mfa),
    ],
)
async def export_audit_events(
    request: Request,
    principal: AdminPrincipal,
    log: AuditLogDep,
    session: DbSession,
    since: AwareDatetime,
    until: AwareDatetime,
    reason: Annotated[str, Query(min_length=1, max_length=MAX_REASON_CHARS)],
    export_format: Annotated[str, Query(alias="format", pattern="^(csv|jsonl)$")] = "csv",
) -> Response:
    rows = await log.list_page(
        session, AuditQuery(since=since, until=until), 0, MAX_EXPORT_ROWS + 1
    )
    if len(rows) > MAX_EXPORT_ROWS:
        raise HTTPException(status_code=UNPROCESSABLE, detail={"code": "range_too_large"})
    verification = ChainVerificationView.of(await log.verify(session))
    await log.record_export(
        session,
        actor=principal.subject_id,
        reason=reason,
        request_id=getattr(request.state, "request_id", None),
        at=datetime.now(UTC),
        detail={
            "format": export_format,
            "since": since.isoformat(),
            "until": until.isoformat(),
            "rows": len(rows),
            "chain_intact": verification.intact,
        },
    )
    body, media_type = (
        _render_csv(rows) if export_format == "csv" else _render_jsonl(rows, verification)
    )
    return Response(
        content=body,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="admin-audit.{export_format}"',
            "X-Audit-Chain-Intact": str(verification.intact).lower(),
            "X-Audit-Chain-Checked": str(verification.checked),
            "X-Audit-Chain-First-Broken-Seq": str(verification.first_broken_seq or ""),
            "Cache-Control": "no-store",
        },
    )


def _render_jsonl(rows: list[AuditRecord], verification: ChainVerificationView) -> tuple[str, str]:
    lines = [json.dumps({"chain_verification": verification.model_dump()})]
    lines.extend(AuditEventView.of(row).model_dump_json() for row in rows)
    return "\n".join(lines) + "\n", "application/x-ndjson"


def _render_csv(rows: list[AuditRecord]) -> tuple[str, str]:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(CSV_COLUMNS)
    for row in rows:
        writer.writerow(
            [
                row.seq,
                row.created_at.isoformat(),
                _csv_safe(row.actor),
                _csv_safe(row.action),
                _csv_safe(row.target),
                _csv_safe(row.reason),
                _csv_safe(row.request_id or ""),
                json.dumps(row.detail, sort_keys=True),
                row.prev_hash,
                row.hash,
            ]
        )
    return buffer.getvalue(), "text/csv"


def _csv_safe(value: str) -> str:
    return f"'{value}" if value.startswith(CSV_FORMULA_PREFIXES) else value
