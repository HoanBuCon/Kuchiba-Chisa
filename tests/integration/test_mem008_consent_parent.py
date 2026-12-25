"""A Private owner reads the guild owner's consent through the stored parent (MEM-008)."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from app.domain.services.memory_policy_resolution import resolve_memory_policy
from app.infrastructure.database.engine import AsyncSessionFactory
from app.infrastructure.database.models.user import User
from app.infrastructure.database.repositories.privacy_preference import (
    SqlAlchemyPrivacyPreferenceRepository,
)
from app.infrastructure.database.repositories.user_repository import SqlAlchemyUserRepository


async def _choose(user_id: UUID, enabled: bool) -> None:
    async with AsyncSessionFactory() as session:
        await SqlAlchemyUserRepository(session).get_or_create_user(user_id)
        await SqlAlchemyPrivacyPreferenceRepository(session).set_memory_policy(
            user_id,
            enabled=enabled,
            retention_days=30 if enabled else None,
            changed_at=datetime.now(UTC),
        )
        await session.commit()


async def _link(user_id: UUID, parent_id: UUID) -> None:
    async with AsyncSessionFactory() as session:
        await SqlAlchemyUserRepository(session).link_consent_parent(user_id, parent_id)
        await session.commit()


async def _allows(user_id: UUID) -> bool:
    async with AsyncSessionFactory() as session:
        repo = SqlAlchemyPrivacyPreferenceRepository(session)
        return (await resolve_memory_policy(repo, user_id)).allows_long_term_memory


@pytest.mark.asyncio
async def test_a_linked_owner_follows_its_parent_until_it_chooses(isolated_postgres) -> None:
    del isolated_postgres
    guild_owner, private_owner = uuid4(), uuid4()

    # Linking twice is the normal case: every Private request does it.
    await _link(private_owner, guild_owner)
    await _link(private_owner, guild_owner)
    assert await _allows(private_owner) is True

    await _choose(guild_owner, False)
    assert await _allows(private_owner) is False

    await _choose(private_owner, True)
    assert await _allows(private_owner) is True
    assert await _allows(guild_owner) is False


@pytest.mark.asyncio
async def test_an_existing_user_gains_a_parent_once(isolated_postgres) -> None:
    del isolated_postgres
    owner, first, second = uuid4(), uuid4(), uuid4()
    async with AsyncSessionFactory() as session:
        await SqlAlchemyUserRepository(session).get_or_create_user(owner)
        await session.commit()

    await _link(owner, first)
    await _link(owner, second)

    async with AsyncSessionFactory() as session:
        assert await session.scalar(select(User.consent_parent_id).where(User.id == owner)) == first
