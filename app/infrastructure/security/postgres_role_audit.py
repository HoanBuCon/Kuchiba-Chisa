"""Role-change audit written to the append-only hash chain (SEC-ADM-007)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.interfaces.audit import AuditQuery, IAdminAuditLog
from app.domain.interfaces.authz import IRoleAuditSink
from app.domain.models.rbac import RoleAuditEvent
from app.domain.services.audit_chain import (
    GENESIS_HASH,
    AuditRecord,
    ChainVerification,
    canonical_payload,
    compute_hash,
    verify_chain,
)
from app.infrastructure.database.models.admin_audit_event import AdminAuditEventModel

# Serializes appenders so two writers never extend the same previous hash.
CHAIN_LOCK_KEY = 7_304_100_007
TARGET_PREFIX = "account:"
EXPORT_ACTION = "audit.export"
EXPORT_TARGET = "audit:export"
ACCOUNT_ERASE_ACTION = "account.erase"


class PostgresRoleAuditSink(IRoleAuditSink):
    async def record(self, session: Any, event: RoleAuditEvent) -> None:
        if not isinstance(session, AsyncSession):
            raise TypeError("PostgresRoleAuditSink requires a SQLAlchemy AsyncSession.")
        await _append(
            session,
            actor=event.actor,
            action=event.action.value,
            target=f"{TARGET_PREFIX}{event.account_id}",
            reason=event.reason,
            request_id=event.request_id,
            created_at=event.at,
            detail=_detail_of(event),
        )


class PostgresAdminAuditLog(IAdminAuditLog):
    async def list_page(
        self, session: Any, query: AuditQuery, after_seq: int, limit: int
    ) -> list[AuditRecord]:
        statement = (
            _filtered(query)
            .where(AdminAuditEventModel.seq > after_seq)
            .order_by(AdminAuditEventModel.seq)
            .limit(limit)
        )
        return [_to_record(row) for row in await session.scalars(statement)]

    async def verify(self, session: Any) -> ChainVerification:
        return await verify_admin_audit_chain(session)

    async def record_export(
        self,
        session: Any,
        *,
        actor: str,
        reason: str,
        request_id: str | None,
        at: datetime,
        detail: dict[str, Any],
    ) -> None:
        await _append(
            session,
            actor=actor,
            action=EXPORT_ACTION,
            target=EXPORT_TARGET,
            reason=reason,
            request_id=request_id,
            created_at=at,
            detail=detail,
        )


async def record_account_erasure(
    session: AsyncSession, *, actor: str, account_id: Any, reason: str, at: datetime
) -> None:
    """Operator erasure from the server shell, in the caller's transaction (SEC-ADM-007)."""
    await _append(
        session,
        actor=actor,
        action=ACCOUNT_ERASE_ACTION,
        target=f"{TARGET_PREFIX}{account_id}",
        reason=reason,
        request_id=None,
        created_at=at,
        detail={},
    )


def _filtered(query: AuditQuery) -> Any:
    statement = select(AdminAuditEventModel)
    if query.action is not None:
        statement = statement.where(AdminAuditEventModel.action == query.action)
    if query.actor is not None:
        statement = statement.where(AdminAuditEventModel.actor == query.actor)
    if query.target is not None:
        statement = statement.where(AdminAuditEventModel.target == query.target)
    if query.since is not None:
        statement = statement.where(AdminAuditEventModel.created_at >= query.since)
    if query.until is not None:
        statement = statement.where(AdminAuditEventModel.created_at < query.until)
    return statement


async def _append(
    session: AsyncSession,
    *,
    actor: str,
    action: str,
    target: str,
    reason: str,
    request_id: str | None,
    created_at: datetime,
    detail: dict[str, Any],
) -> None:
    await session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": CHAIN_LOCK_KEY})
    last_hash = await session.scalar(
        select(AdminAuditEventModel.hash).order_by(AdminAuditEventModel.seq.desc()).limit(1)
    )
    prev_hash = last_hash or GENESIS_HASH
    payload = canonical_payload(
        actor=actor,
        action=action,
        target=target,
        reason=reason,
        request_id=request_id,
        created_at=created_at,
        detail=detail,
    )
    session.add(
        AdminAuditEventModel(
            actor=actor,
            action=action,
            target=target,
            reason=reason,
            request_id=request_id,
            created_at=created_at,
            detail=detail,
            prev_hash=prev_hash,
            hash=compute_hash(prev_hash, payload),
        )
    )
    await session.flush()


async def verify_admin_audit_chain(session: AsyncSession) -> ChainVerification:
    """Report the first row whose link or hash no longer matches (SEC-ADM-007)."""
    rows = await session.scalars(select(AdminAuditEventModel).order_by(AdminAuditEventModel.seq))
    return verify_chain(_to_record(row) for row in rows)


def _detail_of(event: RoleAuditEvent) -> dict[str, Any]:
    return {
        "role": event.role.value,
        "expires_at": event.expires_at.isoformat() if event.expires_at else None,
        "authz_ver_after": event.authz_ver_after,
    }


def _to_record(row: AdminAuditEventModel) -> AuditRecord:
    return AuditRecord(
        seq=row.seq,
        actor=row.actor,
        action=row.action,
        target=row.target,
        reason=row.reason,
        request_id=row.request_id,
        created_at=row.created_at,
        detail=row.detail,
        prev_hash=row.prev_hash,
        hash=row.hash,
    )
