from __future__ import annotations

import time
import uuid
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.entities.emotion import EmotionMutation
from app.domain.entities.emotion import EmotionState as EmotionStateEntity
from app.domain.interfaces.repositories import IEmotionRepository
from app.infrastructure.database.models.emotion_state import EmotionState as EmotionStateModel


def _clamped_add(column: Any, delta: float, low: float, high: float) -> Any:
    return func.least(high, func.greatest(low, column + delta))


def _relationship_values(mutation: EmotionMutation) -> dict[str, Any]:
    """SQL assignments for the RESONA v2 columns; peaks only ever rise (EMO-008)."""
    model = EmotionStateModel
    values: dict[str, Any] = {
        "bond_bucket_trust": _clamped_add(
            model.bond_bucket_trust, mutation.bond_bucket_trust, 0.0, 1.0
        ),
        "bond_bucket_attachment": _clamped_add(
            model.bond_bucket_attachment, mutation.bond_bucket_attachment, 0.0, 1.0
        ),
        "negative_ratio": _clamped_add(model.negative_ratio, mutation.negative_ratio, 0.0, 1.0),
        "mood_valence": _clamped_add(model.mood_valence, mutation.mood_valence, -1.0, 1.0),
    }
    if mutation.trust_peak is not None:
        values["trust_peak"] = func.greatest(model.trust_peak, mutation.trust_peak)
    if mutation.attachment_peak is not None:
        values["attachment_peak"] = func.greatest(model.attachment_peak, mutation.attachment_peak)
    if mutation.last_directive is not None:
        values["last_directive"] = mutation.last_directive
    if mutation.reunion_absence_hours is not None:
        values["reunion_absence_hours"] = mutation.reunion_absence_hours
    if mutation.reunion_messages is not None:
        values["reunion_messages"] = mutation.reunion_messages
    return values


def _relationship_fields(row: Any) -> dict[str, Any]:
    return {
        "trust_peak": float(row.trust_peak),
        "attachment_peak": float(row.attachment_peak),
        "bond_bucket_trust": float(row.bond_bucket_trust),
        "bond_bucket_attachment": float(row.bond_bucket_attachment),
        "negative_ratio": float(row.negative_ratio),
        "mood_valence": float(row.mood_valence),
        "last_directive": row.last_directive,
        "reunion_absence_hours": float(row.reunion_absence_hours),
        "reunion_messages": int(row.reunion_messages),
    }


class SqlAlchemyEmotionRepository(IEmotionRepository):
    """
    SQLAlchemy implementation of IEmotionRepository.
    """

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_emotion_state(self, user_id: uuid.UUID) -> EmotionStateEntity:
        stmt = select(EmotionStateModel).where(EmotionStateModel.user_id == user_id)
        result = await self.session.execute(stmt)
        state_db = result.scalar_one_or_none()
        if not state_db:
            try:
                state_db = EmotionStateModel(
                    user_id=user_id,
                    joy=0.15,        # Match default baseline settings
                    sadness=0.00,
                    trust=0.50,
                    attachment=0.00,
                    irritation=0.00,
                    shyness=0.00,
                    curiosity=0.10,
                    comfort=0.50,
                    updated_at=int(time.time() * 1000)
                )
                self.session.add(state_db)
                await self.session.flush()
                await self.session.refresh(state_db)
            except Exception:
                return EmotionStateEntity(
                    user_id=user_id,
                    joy=0.15,
                    sadness=0.00,
                    trust=0.50,
                    attachment=0.00,
                    irritation=0.00,
                    shyness=0.00,
                    curiosity=0.10,
                    comfort=0.50,
                    updated_at=int(time.time() * 1000)
                )
        return EmotionStateEntity(
            user_id=state_db.user_id,
            **_relationship_fields(state_db),
            joy=float(state_db.joy) if getattr(state_db, "joy", None) is not None else 0.15,
            sadness=float(state_db.sadness) if getattr(state_db, "sadness", None) is not None else 0.00,
            trust=float(state_db.trust) if getattr(state_db, "trust", None) is not None else 0.50,
            attachment=float(state_db.attachment) if getattr(state_db, "attachment", None) is not None else 0.00,
            irritation=float(state_db.irritation) if getattr(state_db, "irritation", None) is not None else 0.00,
            shyness=float(state_db.shyness) if getattr(state_db, "shyness", None) is not None else 0.00,
            curiosity=float(state_db.curiosity) if getattr(state_db, "curiosity", None) is not None else 0.10,
            comfort=float(state_db.comfort) if getattr(state_db, "comfort", None) is not None else 0.50,
            updated_at=state_db.updated_at
        )

    async def update_emotion(self, emotion: EmotionStateEntity) -> None:
        stmt = select(EmotionStateModel).where(EmotionStateModel.user_id == emotion.user_id)
        result = await self.session.execute(stmt)
        state_db = result.scalar_one_or_none()
        if state_db:
            state_db.joy = emotion.joy
            state_db.sadness = emotion.sadness
            state_db.trust = emotion.trust
            state_db.attachment = emotion.attachment
            state_db.irritation = emotion.irritation
            state_db.shyness = getattr(emotion, "shyness", 0.0)
            state_db.curiosity = getattr(emotion, "curiosity", 0.20)
            state_db.comfort = getattr(emotion, "comfort", 0.50)
            state_db.updated_at = emotion.updated_at
        else:
            state_db = EmotionStateModel(
                user_id=emotion.user_id,
                joy=emotion.joy,
                sadness=emotion.sadness,
                trust=emotion.trust,
                attachment=emotion.attachment,
                irritation=emotion.irritation,
                shyness=getattr(emotion, "shyness", 0.0),
                curiosity=getattr(emotion, "curiosity", 0.20),
                comfort=getattr(emotion, "comfort", 0.50),
                updated_at=emotion.updated_at
            )
            self.session.add(state_db)
        await self.session.flush()

    async def apply_mutation(
        self,
        user_id: uuid.UUID,
        mutation: EmotionMutation,
        *,
        updated_at: int,
    ) -> EmotionStateEntity:
        dimensions = (
            "joy",
            "sadness",
            "trust",
            "attachment",
            "irritation",
            "shyness",
            "curiosity",
            "comfort",
        )
        values = {
            name: func.least(
                1.0,
                func.greatest(
                    0.0,
                    getattr(EmotionStateModel, name) + getattr(mutation, name),
                ),
            )
            for name in dimensions
        }
        values.update(_relationship_values(mutation))
        values["updated_at"] = func.greatest(EmotionStateModel.updated_at, updated_at)
        row = (
            await self.session.execute(
                update(EmotionStateModel)
                .where(EmotionStateModel.user_id == user_id)
                .values(**values)
                .returning(EmotionStateModel)
            )
        ).scalar_one()
        return EmotionStateEntity(
            user_id=row.user_id,
            joy=float(row.joy),
            sadness=float(row.sadness),
            trust=float(row.trust),
            attachment=float(row.attachment),
            irritation=float(row.irritation),
            shyness=float(row.shyness),
            curiosity=float(row.curiosity),
            comfort=float(row.comfort),
            updated_at=row.updated_at,
            **_relationship_fields(row),
        )

    async def delete_all_for_user(self, user_id: uuid.UUID) -> None:
        from sqlalchemy import delete
        await self.session.execute(delete(EmotionStateModel).where(EmotionStateModel.user_id == user_id).execution_options(synchronize_session=False))
        await self.session.flush()
