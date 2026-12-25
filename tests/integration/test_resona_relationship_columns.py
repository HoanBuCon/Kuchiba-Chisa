"""RESONA v2 relationship columns round-trip through the repository (EMO-008)."""

from __future__ import annotations

from uuid import uuid4

from app.domain.entities.emotion import EmotionMutation
from app.infrastructure.database.engine import AsyncSessionFactory
from app.infrastructure.database.repositories.emotion_repository import (
    SqlAlchemyEmotionRepository,
)
from app.infrastructure.database.repositories.user_repository import SqlAlchemyUserRepository
from app.shared.utils.user_identity import normalize_user_id


async def _apply(owner: str, mutation: EmotionMutation):
    user_id = normalize_user_id(owner)
    async with AsyncSessionFactory() as session:
        await SqlAlchemyUserRepository(session).get_or_create_user(user_id)
        repository = SqlAlchemyEmotionRepository(session)
        before = await repository.get_emotion_state(user_id)
        after = await repository.apply_mutation(user_id, mutation, updated_at=before.updated_at)
        await session.commit()
        return before, after


async def test_a_new_state_starts_with_neutral_relationship_columns() -> None:
    before, _ = await _apply(f"it-resona-{uuid4()}", EmotionMutation())

    assert (before.trust_peak, before.attachment_peak) == (0.5, 0.0)
    assert (before.bond_bucket_trust, before.negative_ratio, before.mood_valence) == (0.0, 0.0, 0.0)
    assert before.last_directive is None


async def test_peaks_only_rise_and_other_columns_add_within_their_range() -> None:
    owner = f"it-resona-{uuid4()}"
    await _apply(owner, EmotionMutation(trust_peak=0.8, attachment_peak=0.6, last_directive="warm"))

    _, after = await _apply(
        owner,
        EmotionMutation(
            trust_peak=0.7,
            attachment_peak=0.9,
            bond_bucket_trust=0.4,
            negative_ratio=-0.5,
            mood_valence=-2.0,
        ),
    )

    assert (after.trust_peak, after.attachment_peak) == (0.8, 0.9)
    assert (after.bond_bucket_trust, after.negative_ratio, after.mood_valence) == (0.4, 0.0, -1.0)
    assert after.last_directive == "warm"


async def test_the_reunion_sitting_columns_start_empty_and_are_set_absolutely() -> None:
    owner = f"it-resona-{uuid4()}"
    before, _ = await _apply(owner, EmotionMutation())
    assert (before.reunion_absence_hours, before.reunion_messages) == (0.0, 0)

    _, opened = await _apply(
        owner, EmotionMutation(reunion_absence_hours=72.0, reunion_messages=1)
    )
    _, counted = await _apply(owner, EmotionMutation(reunion_messages=2))
    _, untouched = await _apply(owner, EmotionMutation())

    assert (opened.reunion_absence_hours, opened.reunion_messages) == (72.0, 1)
    assert (counted.reunion_absence_hours, counted.reunion_messages) == (72.0, 2)
    assert (untouched.reunion_absence_hours, untouched.reunion_messages) == (72.0, 2)
