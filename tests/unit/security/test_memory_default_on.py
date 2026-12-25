"""MEM-001/MEM-007/MEM-008: memory is on by default for members and never on for guests."""

from __future__ import annotations

from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.application.privacy import MemoryPolicyService
from app.application.turns.delivery import worth_remembering
from app.domain.interfaces.embedding_provider import EmbeddingUnavailableError
from app.domain.models.privacy import DEFAULT_MEMORY_RETENTION_DAYS, MemoryPrivacyPolicy
from app.domain.services.chat_pipeline.context import ChatContext
from app.domain.services.chat_pipeline.stages.initialization_stage import InitializationStage
from app.domain.services.memory_policy_resolution import resolve_memory_policy
from app.domain.value_objects.principal import PrincipalContext
from app.infrastructure.background.job_handlers import (
    BackgroundTurnSourceReader,
    DurableJobPayloadError,
)
from app.infrastructure.database.repositories.privacy_preference import (
    SqlAlchemyPrivacyPreferenceRepository,
)
from app.infrastructure.knowledge import personal_context as personal_context_module
from app.interface.api.routes import chat
from app.interface.api.schemas.chat import MemoryConsentRequest


def _principal(authentication: str) -> PrincipalContext:
    return PrincipalContext(
        subject_id="verified-user",
        tenant_id=None,
        channel_id=None,
        source="web",
        kind="user",
        scopes=frozenset({"chat:write"}),
        authentication=authentication,
    )


def _session_with_rows(*rows):
    return SimpleNamespace(scalar=AsyncMock(side_effect=list(rows)))


def _opted_out_row():
    return SimpleNamespace(long_term_memory_enabled=False, retention_days=None, consented_at=None)


def _service(repo, **extra) -> MemoryPolicyService:
    return MemoryPolicyService(
        user_repo_factory=lambda _: extra.get("user_repo", MagicMock()),
        conversation_repo_factory=lambda _: extra.get("conversation_repo", MagicMock()),
        privacy_repo_factory=lambda _: repo,
        vector_store=extra.get("vector_store", MagicMock()),
        image_storage=MagicMock(),
        personal_data_factory=extra.get("personal_data_factory"),
    )


@pytest.mark.asyncio
async def test_member_without_a_stored_choice_has_memory_on_with_default_retention() -> None:
    # No own row and no consent parent.
    repo = SqlAlchemyPrivacyPreferenceRepository(_session_with_rows(None, None))

    policy = await resolve_memory_policy(repo, uuid4())

    assert policy.allows_long_term_memory is True
    assert policy.retention_days == DEFAULT_MEMORY_RETENTION_DAYS == 365
    assert policy.consented_at is None


@pytest.mark.asyncio
async def test_member_who_opted_out_stays_off() -> None:
    repo = SqlAlchemyPrivacyPreferenceRepository(_session_with_rows(_opted_out_row()))

    policy = await repo.get_stored_policy(uuid4())

    assert policy.allows_long_term_memory is False


@pytest.mark.asyncio
async def test_resolver_gives_guests_off_without_reading_the_store() -> None:
    repo = MagicMock()
    repo.get_stored_policy = AsyncMock(return_value=MemoryPrivacyPolicy.member_default())

    guest = await resolve_memory_policy(repo, uuid4(), is_guest=True)
    member = await resolve_memory_policy(repo, uuid4(), is_guest=False)

    assert guest.allows_long_term_memory is False
    assert member.allows_long_term_memory is True
    repo.get_stored_policy.assert_awaited_once()


def test_principal_is_guest_only_when_anonymous() -> None:
    assert _principal("anonymous").is_guest is True
    assert _principal("account").is_guest is False
    assert _principal("workload").is_guest is False


@pytest.mark.asyncio
async def test_extraction_job_is_accepted_for_default_member_and_refused_after_opt_out() -> None:
    member_id = uuid4()
    user = SimpleNamespace(discord_id="123", id=member_id)

    def reader(*rows):
        @asynccontextmanager
        async def factory():
            yield _session_with_rows(*rows)

        return BackgroundTurnSourceReader(factory)

    assert await reader(user, None, None).ensure_consent(member_id) == "123"
    with pytest.raises(DurableJobPayloadError):
        await reader(user, _opted_out_row()).ensure_consent(member_id)


def test_guest_turn_is_neverworth_remembering() -> None:
    record = SimpleNamespace(lane="companion")

    guest = SimpleNamespace(is_guest=True)
    member = SimpleNamespace(is_guest=False)

    assert worth_remembering(guest, record) is False
    assert worth_remembering(member, record) is True


def _personal_context(monkeypatch, policy_repo):
    @asynccontextmanager
    async def sessions():
        yield SimpleNamespace(commit=AsyncMock())

    user_repo = MagicMock(get_or_create_user=AsyncMock())
    emotion_repo = MagicMock(
        get_emotion_state=AsyncMock(return_value=MagicMock(values=lambda: {}))
    )
    monkeypatch.setattr(personal_context_module, "SqlAlchemyUserRepository", lambda _: user_repo)
    monkeypatch.setattr(
        personal_context_module, "SqlAlchemyEmotionRepository", lambda _: emotion_repo
    )
    monkeypatch.setattr(
        personal_context_module, "SqlAlchemyPrivacyPreferenceRepository", lambda _: policy_repo
    )
    core = MagicMock(get=AsyncMock(return_value=None))
    retriever = MagicMock(retrieve_memories=AsyncMock(return_value=[]))
    embedder = MagicMock(embed_text=AsyncMock(return_value=[0.0]))
    loader = personal_context_module.PostgresPersonalContext(sessions, retriever, embedder, core)
    return loader, core, retriever


@pytest.mark.asyncio
async def test_v2_turn_loads_memory_for_default_member_but_never_for_guest(monkeypatch) -> None:
    repo = MagicMock(get_stored_policy=AsyncMock(return_value=MemoryPrivacyPolicy.member_default()))
    loader, core, retriever = _personal_context(monkeypatch, repo)

    await loader.load("web:g", is_guest=True, question="q")
    core.get.assert_not_awaited()
    retriever.retrieve_memories.assert_not_awaited()

    await loader.load("user", is_guest=False, question="q")
    core.get.assert_awaited_once()
    retriever.retrieve_memories.assert_awaited_once()


@pytest.mark.asyncio
async def test_v1_initialization_treats_a_guest_as_off_even_if_the_store_says_on() -> None:
    privacy_repo = MagicMock(
        get_stored_policy=AsyncMock(return_value=MemoryPrivacyPolicy.member_default())
    )
    user_repo = MagicMock(get_or_create_user=AsyncMock())
    user_repo.get_user_stats = AsyncMock(return_value=MagicMock(interaction_count=0))
    emotion_repo = MagicMock(get_emotion_state=AsyncMock(return_value=MagicMock()))
    conversation_repo = MagicMock()
    conversation_repo.get_or_create_conversation = AsyncMock(return_value=uuid4())
    conversation_repo.get_recent_history = AsyncMock(return_value=[])
    conversation_repo.get_latest_summary = AsyncMock(return_value=None)
    context = ChatContext(
        session=MagicMock(commit=AsyncMock()),
        user_id=str(uuid4()),
        user_message="hi",
        is_guest=True,
    )
    stage = InitializationStage(
        user_repo_factory=lambda _: user_repo,
        emotion_repo_factory=lambda _: emotion_repo,
        conv_repo_factory=lambda _: conversation_repo,
        privacy_repo_factory=lambda _: privacy_repo,
    )

    result = await stage.process(context)

    assert result.memory_privacy_policy.allows_long_term_memory is False
    privacy_repo.get_stored_policy.assert_not_awaited()


@pytest.mark.asyncio
async def test_consent_get_shows_the_member_default_and_a_guest_sees_off() -> None:
    repo = MagicMock(get_stored_policy=AsyncMock(return_value=MemoryPrivacyPolicy.member_default()))
    service = _service(repo)

    member = await chat.get_memory_consent(
        principal=_principal("account"), session=MagicMock(), memory_policy_service=service
    )
    guest = await chat.get_memory_consent(
        principal=_principal("anonymous"), session=MagicMock(), memory_policy_service=service
    )

    assert (member.enabled, member.retention_days, member.consented_at) == (True, 365, None)
    assert (guest.enabled, guest.retention_days) == (False, None)


@pytest.mark.asyncio
async def test_guest_cannot_turn_memory_on() -> None:
    service = SimpleNamespace(update=AsyncMock())

    with pytest.raises(HTTPException) as denied:
        await chat.set_memory_consent(
            request=MemoryConsentRequest(enabled=True, retention_days=30),
            principal=_principal("anonymous"),
            session=MagicMock(),
            memory_policy_service=service,
        )

    assert denied.value.status_code == 403
    service.update.assert_not_awaited()


@pytest.mark.asyncio
async def test_opting_out_after_the_default_still_erases_derived_memory() -> None:
    user_id = uuid4()
    privacy_repo = MagicMock(
        get_stored_policy=AsyncMock(return_value=MemoryPrivacyPolicy.member_default()),
        set_memory_policy=AsyncMock(return_value=MemoryPrivacyPolicy()),
    )
    vector_store = MagicMock(delete_by_user=AsyncMock())
    personal_data = MagicMock(
        delete_core_memory=AsyncMock(),
        delete_facts=AsyncMock(),
        delete_memory_texts=AsyncMock(),
    )
    service = _service(
        privacy_repo,
        user_repo=MagicMock(get_or_create_user=AsyncMock()),
        conversation_repo=MagicMock(get_image_ids_for_user=AsyncMock(return_value=[])),
        vector_store=vector_store,
        personal_data_factory=lambda _: personal_data,
    )

    policy = await service.update(MagicMock(), user_id, enabled=False, retention_days=None)

    assert policy.allows_long_term_memory is False
    assert vector_store.delete_by_user.await_count == 3
    personal_data.delete_core_memory.assert_awaited_once_with(str(user_id))


@pytest.mark.asyncio
async def test_embedding_outage_drops_memories_instead_of_failing_the_turn(monkeypatch) -> None:
    repo = MagicMock(get_stored_policy=AsyncMock(return_value=MemoryPrivacyPolicy.member_default()))
    loader, _core, retriever = _personal_context(monkeypatch, repo)
    loader._embedder.embed_text = AsyncMock(side_effect=EmbeddingUnavailableError("down"))

    loaded = await loader.load("user", is_guest=False, question="q")

    assert loaded.memories == ()
    assert "memory_embedding_unavailable" in loaded.degraded
    retriever.retrieve_memories.assert_not_awaited()
    assert await loader.recall("user", "q") == ()
