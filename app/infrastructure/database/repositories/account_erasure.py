"""Postgres side of account erasure: what survives memory erasure but belongs to the account."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models.background_job import BackgroundJobType
from app.domain.models.ingestion_source import ERASED_SUBJECT
from app.domain.models.rbac import Role
from app.infrastructure.database.models.account import AccountModel
from app.infrastructure.database.models.background_job import DurableBackgroundJobModel
from app.infrastructure.database.models.ingestion import ChunkStateModel
from app.infrastructure.database.models.lore_parent import LoreParentModel
from app.infrastructure.database.models.role_assignment import RoleAssignmentModel
from app.infrastructure.database.repositories.authz_repository import SqlAlchemyAuthzRepository
from app.infrastructure.database.repositories.ingestion_source import IngestionSourceRepository


class SqlAlchemyAccountErasure:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def holds_admin_role(self, account_id: UUID) -> bool:
        state = await SqlAlchemyAuthzRepository(self._session).get_state(account_id)
        if state is None:
            return False
        now = datetime.now(UTC)
        return any(a.role is Role.ADMIN and a.is_active(now) for a in state.assignments)

    async def export_ids(self, account_id: UUID) -> list[UUID]:
        ids = await self._session.scalars(
            select(DurableBackgroundJobModel.id).where(
                DurableBackgroundJobModel.job_type == BackgroundJobType.DATA_EXPORT.value,
                DurableBackgroundJobModel.principal_id == account_id,
            )
        )
        return list(ids)

    async def erase_records(self, account_id: UUID, owner: str) -> None:
        await self._delete_private_lore(owner)
        sources = IngestionSourceRepository(self._session)
        # Disabling selects by subject, which forgetting overwrites.
        await sources.disable_for_subject(owner)
        await sources.forget_subject(owner)
        await self._forget_role_actor(owner)
        # Last: the cascade takes identities, sessions, tokens, MFA and the account's own roles.
        await self._session.execute(delete(AccountModel).where(AccountModel.id == account_id))

    async def _delete_private_lore(self, owner: str) -> None:
        private = (
            LoreParentModel.access_scope == "user",
            LoreParentModel.access_subject_id == owner,
        )
        # Chunk state references the parents without a cascade.
        await self._session.execute(
            delete(ChunkStateModel).where(
                ChunkStateModel.parent_id.in_(select(LoreParentModel.id).where(*private))
            )
        )
        await self._session.execute(delete(LoreParentModel).where(*private))

    async def _forget_role_actor(self, owner: str) -> None:
        """Other people's assignments keep their history without naming this account."""
        for column in (RoleAssignmentModel.granted_by, RoleAssignmentModel.revoked_by):
            await self._session.execute(
                update(RoleAssignmentModel)
                .where(column == owner)
                .values({column: ERASED_SUBJECT})
            )
