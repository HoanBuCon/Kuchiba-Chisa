"""MEM-011: memory text lives in Postgres and the Qdrant index is rebuilt from it."""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.application.usecases.rebuild_memory_index import RebuildMemoryIndexUseCase
from app.domain.interfaces.llm_provider import LLMResponse
from app.domain.interfaces.memory_text_store import StoredMemory
from app.domain.services.memory_extractor import MemoryExtractor
from app.infrastructure.database.repositories.core_memory_store import SqlAlchemyPersonalDataPurge
from app.infrastructure.database.repositories.memory_text_store import PostgresMemoryTextStore

OWNER = str(uuid.uuid4())


def _llm_response(parsed: dict) -> LLMResponse:
    return LLMResponse(
        raw_content="{}",
        parsed=parsed,
        input_tokens=1,
        output_tokens=1,
        model="test",
        finish_reason="stop",
    )


def _extractor(
    llm_responses: list[LLMResponse], existing: list[dict]
) -> tuple[MemoryExtractor, MagicMock, MagicMock]:
    llm = MagicMock()
    llm.generate = AsyncMock(side_effect=llm_responses)
    embedder = MagicMock()
    embedder.embed_text = AsyncMock(return_value=[0.1] * 4)
    vector_store = MagicMock()
    vector_store.search_by_user = AsyncMock(return_value=existing)
    vector_store.upsert_memory = AsyncMock()
    vector_store.delete_points = AsyncMock()
    text_store = MagicMock()
    text_store.save = AsyncMock()
    text_store.delete = AsyncMock()
    extractor = MemoryExtractor(llm, embedder, vector_store, text_store=text_store)
    return extractor, vector_store, text_store


def _new_job_fact() -> dict:
    fact = {"type": "user_fact", "content": "Senpai làm ở công ty mới", "importance_score": 0.9}
    return {"facts": [fact]}


async def _extract(extractor: MemoryExtractor) -> int:
    return await extractor.extract_and_store_batch(
        user_id=OWNER,
        conversation_id="thread-1",
        history=[],
        current_user_message="anh đổi sang làm ở công ty mới",
        current_assistant_reply="Chúc mừng Senpai nhé",
        propagate_errors=True,
    )


@pytest.mark.asyncio
async def test_extracted_memory_text_is_saved_with_the_qdrant_point_id() -> None:
    facts = _new_job_fact()
    extractor, vector_store, text_store = _extractor([_llm_response(facts)], existing=[])

    assert await _extract(extractor) == 1

    saved: StoredMemory = text_store.save.await_args.args[0]
    point = vector_store.upsert_memory.await_args.kwargs
    assert saved.memory_id == point["point_id"]
    assert saved.owner == OWNER
    assert saved.content == "Senpai làm ở công ty mới"
    assert saved.conversation_id == "thread-1"
    assert saved.created_at == point["payload"].created_at


@pytest.mark.asyncio
async def test_superseded_memory_is_removed_from_postgres_too() -> None:
    facts = _new_job_fact()
    reconcile = {
        "reconciliations": [
            {"index": 0, "action": "CONTRADICT", "conflicting_candidate_index": 0, "reasoning": "x"}
        ]
    }
    old = [{"id": "11111111-1111-1111-1111-111111111111", "payload": {"text_content": "cũ"}}]
    extractor, vector_store, text_store = _extractor(
        [_llm_response(facts), _llm_response(reconcile)], existing=old
    )

    await _extract(extractor)

    text_store.delete.assert_awaited_once_with(["11111111-1111-1111-1111-111111111111"])
    vector_store.delete_points.assert_awaited_once()


@pytest.mark.asyncio
async def test_extractor_without_a_text_store_still_stores_vectors() -> None:
    facts = _new_job_fact()
    extractor, vector_store, _ = _extractor([_llm_response(facts)], existing=[])
    extractor.text_store = None

    assert await _extract(extractor) == 1
    vector_store.upsert_memory.assert_awaited_once()


def _stored(content: str, owner: str = OWNER) -> StoredMemory:
    return StoredMemory(
        memory_id=str(uuid.uuid4()),
        owner=owner,
        conversation_id="thread-1",
        memory_type="shared_story",
        content=content,
        importance_score=0.8,
        created_at=1_700_000_000,
        expires_at=1_800_000_000,
    )


@pytest.mark.asyncio
async def test_rebuild_reindexes_every_memory_with_its_original_id_and_payload() -> None:
    memories = [_stored("một"), _stored("hai")]
    text_store = MagicMock()
    text_store.list_memories = AsyncMock(return_value=memories)
    embedder = MagicMock()
    embedder.embed_batch = AsyncMock(return_value=[[0.1], [0.2]])
    vector_store = MagicMock()
    vector_store.upsert_memory = AsyncMock()

    count = await RebuildMemoryIndexUseCase(text_store, embedder, vector_store).execute(OWNER)

    assert count == 2
    text_store.list_memories.assert_awaited_once_with(OWNER)
    assert embedder.embed_batch.await_args.args == (["một", "hai"],)
    calls = vector_store.upsert_memory.await_args_list
    assert [call.kwargs["point_id"] for call in calls] == [m.memory_id for m in memories]
    payload = calls[0].kwargs["payload"]
    assert (payload.user_id, payload.conversation_id, payload.memory_type) == (
        OWNER,
        "thread-1",
        "shared_story",
    )
    assert (payload.text_content, payload.created_at, payload.expires_at) == (
        "một",
        1_700_000_000,
        1_800_000_000,
    )


@pytest.mark.asyncio
async def test_rebuild_with_nothing_stored_touches_no_index() -> None:
    text_store = MagicMock()
    text_store.list_memories = AsyncMock(return_value=[])
    embedder = MagicMock()
    embedder.embed_batch = AsyncMock()
    vector_store = MagicMock()

    assert await RebuildMemoryIndexUseCase(text_store, embedder, vector_store).execute() == 0
    embedder.embed_batch.assert_not_awaited()


class _Session:
    def __init__(self) -> None:
        self.statements: list[object] = []
        self.commit = AsyncMock()

    async def __aenter__(self) -> _Session:
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    async def execute(self, statement: object) -> None:
        self.statements.append(statement)


@pytest.mark.asyncio
async def test_postgres_save_ensures_the_owner_row_then_stores_the_text() -> None:
    session = _Session()
    store = PostgresMemoryTextStore(lambda: session)

    await store.save(_stored("nội dung"))

    compiled = [str(statement) for statement in session.statements]
    assert compiled[0].startswith("INSERT INTO users")
    assert "ON CONFLICT (id) DO NOTHING" in compiled[0]
    assert compiled[1].startswith("INSERT INTO memory_metadata")
    assert "content" in compiled[1]
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_postgres_delete_of_nothing_opens_no_session() -> None:
    store = PostgresMemoryTextStore(lambda: pytest.fail("no session expected"))

    await store.delete([])


@pytest.mark.asyncio
async def test_purge_deletes_the_owners_memory_texts() -> None:
    session = MagicMock()
    session.execute = AsyncMock()

    await SqlAlchemyPersonalDataPurge(session).delete_memory_texts(OWNER)

    statement = session.execute.await_args.args[0]
    assert str(statement).startswith("DELETE FROM memory_metadata WHERE")
    assert "user_id" in str(statement)


@pytest.mark.asyncio
async def test_rebuild_after_withdrawal_restores_nothing() -> None:
    rows = [_stored("một"), _stored("hai")]

    async def list_memories(owner: str | None = None) -> list[StoredMemory]:
        return [row for row in rows if owner in (None, row.owner)]

    text_store = MagicMock()
    text_store.list_memories = list_memories
    embedder = MagicMock()
    embedder.embed_batch = AsyncMock()
    vector_store = MagicMock()
    vector_store.upsert_memory = AsyncMock()
    rows.clear()  # what the purge's DELETE leaves behind

    assert await RebuildMemoryIndexUseCase(text_store, embedder, vector_store).execute() == 0
    vector_store.upsert_memory.assert_not_awaited()
