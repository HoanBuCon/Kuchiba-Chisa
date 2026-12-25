"""Synchronous write of a memory the user asked for, gated on consent (MEM-006, MEM-007)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from app.domain.interfaces.explicit_memory import RememberOutcome
from app.domain.services.memory_extractor import MemoryExtractor
from app.domain.services.memory_policy_resolution import resolve_memory_policy
from app.infrastructure.database.repositories.privacy_preference import (
    SqlAlchemyPrivacyPreferenceRepository,
)
from app.shared.utils.user_identity import normalize_user_id, normalize_user_id_str


class PostgresExplicitMemoryWriter:
    def __init__(self, session_factory: Callable[[], Any], extractor: MemoryExtractor) -> None:
        self._sessions = session_factory
        self._extractor = extractor

    async def remember(
        self, owner: str, conversation_id: str, content: str, idempotency_key: str
    ) -> RememberOutcome:
        async with self._sessions() as session:
            policy = await resolve_memory_policy(
                SqlAlchemyPrivacyPreferenceRepository(session), normalize_user_id(owner)
            )
        if not policy.allows_long_term_memory:
            return RememberOutcome.NO_CONSENT
        stored = await self._extractor.store_explicit(
            normalize_user_id_str(owner),
            conversation_id,
            content,
            idempotency_key,
            expires_at=policy.retention_expiry_epoch(),
        )
        return RememberOutcome.STORED if stored else RememberOutcome.NOT_STORED
