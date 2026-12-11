"""EMO-001, EMO-008: the RESONA_V3 relationship and mood flags reach the persistence path."""

from __future__ import annotations

import time
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID

import pytest

from app.config.settings import Settings
from app.domain.entities.emotion import EmotionState
from app.domain.services.resona import mood
from app.domain.services.resona.turn_update import pick_directive
from app.infrastructure.knowledge import personal_context as personal_context_module

USER = UUID("00000000-0000-0000-0000-000000000042")
SENTIMENT = {
    "reaction": "flustered_affection",
    "user_stance": "loving",
    "intensity": 0.6,
    "variance": 0.0,
    "user_act": "affection",
    "strength": "medium",
}


def _loader(monkeypatch, stored: EmotionState, **flags):
    @asynccontextmanager
    async def sessions():
        yield SimpleNamespace(commit=AsyncMock())

    repository = MagicMock(
        get_emotion_state=AsyncMock(return_value=stored), apply_mutation=AsyncMock()
    )
    users = MagicMock(get_or_create_user=AsyncMock())
    memory_off = SimpleNamespace(allows_long_term_memory=False)
    monkeypatch.setattr(personal_context_module, "SqlAlchemyUserRepository", lambda _: users)
    monkeypatch.setattr(
        personal_context_module, "SqlAlchemyEmotionRepository", lambda _: repository
    )
    monkeypatch.setattr(
        personal_context_module, "SqlAlchemyPrivacyPreferenceRepository", MagicMock()
    )
    monkeypatch.setattr(
        personal_context_module, "resolve_memory_policy", AsyncMock(return_value=memory_off)
    )
    loader = personal_context_module.PostgresPersonalContext(
        sessions, MagicMock(), MagicMock(), MagicMock(), **flags
    )
    return loader, repository


def _stored(**values) -> EmotionState:
    defaults = {"trust": 0.6, "attachment": 0.3, "trust_peak": 0.6, "attachment_peak": 0.3}
    return EmotionState(user_id=USER, updated_at=int(time.time() * 1000), **(defaults | values))


def test_both_flags_default_off() -> None:
    assert Settings.model_fields["RESONA_V3_RELATIONSHIP"].default is False
    assert Settings.model_fields["RESONA_V3_MOOD"].default is False


@pytest.mark.asyncio
async def test_flags_off_persist_the_legacy_mutation(monkeypatch) -> None:
    loader, repository = _loader(monkeypatch, _stored())
    await loader.apply_sentiment("owner", SENTIMENT)
    mutation = repository.apply_mutation.await_args.args[1]
    assert mutation.trust_peak is None
    assert mutation.last_directive is None
    assert mutation.mood_valence == 0.0


@pytest.mark.asyncio
async def test_relationship_flag_persists_the_bond_columns(monkeypatch) -> None:
    loader, repository = _loader(monkeypatch, _stored(), relationship=True)
    await loader.apply_sentiment("owner", SENTIMENT)
    mutation = repository.apply_mutation.await_args.args[1]
    assert mutation.trust_peak is not None and mutation.trust_peak > 0.6
    assert mutation.bond_bucket_trust > 0.0
    assert mutation.last_directive is None


@pytest.mark.asyncio
async def test_mood_flag_persists_valence_and_directive(monkeypatch) -> None:
    loader, repository = _loader(monkeypatch, _stored(), mood=True)
    await loader.apply_sentiment("owner", SENTIMENT)
    mutation = repository.apply_mutation.await_args.args[1]
    assert mutation.mood_valence > 0.0
    assert mutation.last_directive is not None


@pytest.mark.asyncio
async def test_mood_flag_holds_the_last_directive_on_read(monkeypatch) -> None:
    pouting = _stored(irritation=0.41, trust=0.7)
    last = mood.directive_key(pick_directive(pouting))
    cooled = _stored(irritation=0.38, trust=0.7, last_directive=last)

    shown = (
        await _loader(monkeypatch, cooled, mood=True)[0].load("owner", is_guest=False, question="q")
    ).emotion
    plain = (
        await _loader(monkeypatch, cooled)[0].load("owner", is_guest=False, question="q")
    ).emotion

    assert mood.directive_key(pick_directive(shown)) == last
    assert plain is cooled


@pytest.mark.asyncio
async def test_the_no_commit_path_passes_the_message_so_crisis_wording_is_seen(
    monkeypatch,
) -> None:
    rude = {"user_act": "rude", "strength": "high"}
    loader, repository = _loader(monkeypatch, _stored(), appraisal=True)

    await loader.apply_sentiment("owner", rude, message="hôm nay trời đẹp")
    plain = repository.apply_mutation.await_args.args[1]
    await loader.apply_sentiment("owner", rude, message="mình chán sống quá")
    crisis = repository.apply_mutation.await_args.args[1]

    assert crisis.irritation != plain.irritation
