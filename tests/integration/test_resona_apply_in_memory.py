"""EMO-003: the in-memory twin of apply_mutation agrees with the repository, column by column."""

from __future__ import annotations

from dataclasses import fields
from uuid import uuid4

from app.domain.entities.emotion import EmotionMutation
from app.domain.services.resona.turn_update import apply_in_memory
from app.infrastructure.database.engine import AsyncSessionFactory
from app.infrastructure.database.repositories.emotion_repository import (
    SqlAlchemyEmotionRepository,
)
from app.infrastructure.database.repositories.user_repository import SqlAlchemyUserRepository
from app.shared.utils.user_identity import normalize_user_id

MUTATIONS = (
    EmotionMutation(trust=0.2, attachment=-0.5, trust_peak=0.95, mood_valence=0.9),
    EmotionMutation(
        irritation=2.0,
        trust_peak=0.4,
        attachment_peak=0.7,
        bond_bucket_trust=0.3,
        bond_bucket_attachment=-0.2,
        negative_ratio=-1.0,
        mood_valence=-3.0,
        last_directive="emo:pout",
        reunion_absence_hours=72.0,
        reunion_messages=1,
    ),
    EmotionMutation(),
)


async def test_apply_in_memory_matches_the_repository_over_a_run_of_mutations() -> None:
    user_id = normalize_user_id(f"it-resona-twin-{uuid4()}")
    async with AsyncSessionFactory() as session:
        await SqlAlchemyUserRepository(session).get_or_create_user(user_id)
        repository = SqlAlchemyEmotionRepository(session)
        twin = await repository.get_emotion_state(user_id)
        for step, mutation in enumerate(MUTATIONS, start=1):
            updated_at = twin.updated_at + step
            persisted = await repository.apply_mutation(user_id, mutation, updated_at=updated_at)
            twin = apply_in_memory(twin, mutation, updated_at)
            for name in (column.name for column in fields(twin) if column.name != "user_id"):
                assert getattr(twin, name) == getattr(persisted, name), name
        await session.rollback()
