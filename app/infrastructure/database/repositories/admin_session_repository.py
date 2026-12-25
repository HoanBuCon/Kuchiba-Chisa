"""SQLAlchemy persistence for Admin sessions."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.interfaces.admin_session import IAdminSessionRepository
from app.domain.models.admin_session import AdminSessionRecord
from app.infrastructure.database.models.admin_session import AdminSessionModel


class SqlAlchemyAdminSessionRepository(IAdminSessionRepository):
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(self, record: AdminSessionRecord) -> None:
        self.session.add(
            AdminSessionModel(
                id=record.id,
                account_id=record.account_id,
                token_hash=record.token_hash,
                csrf_hash=record.csrf_hash,
                authz_ver=record.authz_ver,
                enrollment_only=record.enrollment_only,
                created_at=record.created_at,
                last_seen_at=record.last_seen_at,
                expires_at=record.expires_at,
            )
        )
        await self.session.flush()

    async def get_by_token_hash(self, token_hash: str) -> AdminSessionRecord | None:
        row = await self.session.scalar(
            select(AdminSessionModel).where(AdminSessionModel.token_hash == token_hash)
        )
        if row is None:
            return None
        return AdminSessionRecord(
            id=row.id,
            account_id=row.account_id,
            token_hash=row.token_hash,
            csrf_hash=row.csrf_hash,
            authz_ver=row.authz_ver,
            enrollment_only=row.enrollment_only,
            created_at=row.created_at,
            last_seen_at=row.last_seen_at,
            expires_at=row.expires_at,
            revoked_at=row.revoked_at,
        )

    async def touch(self, session_id: uuid.UUID, now: datetime) -> None:
        await self.session.execute(
            update(AdminSessionModel)
            .where(AdminSessionModel.id == session_id)
            .values(last_seen_at=now)
        )

    async def promote(self, session_id: uuid.UUID, expires_at: datetime) -> None:
        await self.session.execute(
            update(AdminSessionModel)
            .where(AdminSessionModel.id == session_id)
            .values(enrollment_only=False, expires_at=expires_at)
        )

    async def revoke(self, session_id: uuid.UUID, now: datetime) -> None:
        await self.session.execute(
            update(AdminSessionModel)
            .where(AdminSessionModel.id == session_id, AdminSessionModel.revoked_at.is_(None))
            .values(revoked_at=now)
        )

    async def revoke_all(self, account_id: uuid.UUID, now: datetime) -> int:
        result = await self.session.execute(
            update(AdminSessionModel)
            .where(
                AdminSessionModel.account_id == account_id, AdminSessionModel.revoked_at.is_(None)
            )
            .values(revoked_at=now)
        )
        return int(getattr(result, "rowcount", 0) or 0)
