"""MEM-008: a person views, edits and deletes their own memories and facts, and no one else's."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.application.dependencies import (
    get_chat_admission_control,
    get_manage_personal_memory_use_case,
)
from app.application.security.memory_subject import memory_subject
from app.application.usecases.manage_personal_memory import ManagePersonalMemoryUseCase
from app.config.settings import settings
from app.domain.interfaces.memory_facts import MemoryFact
from app.domain.interfaces.memory_text_store import StoredMemory
from app.domain.models.rbac import guest_permissions
from app.domain.value_objects.principal import PrincipalContext
from app.infrastructure.database.engine import get_db_session
from app.infrastructure.database.repositories.memory_fact_repository import (
    SqlAlchemyMemoryFactRepository,
)
from app.interface.api.dependencies.security import (
    get_current_principal,
    get_effective_permissions,
)
from tests.unit.security.admission_fakes import AllowAllAdmission
from tests.unit.v2_router_support import mount_v2

MEMBER = PrincipalContext(
    subject_id="00000000-0000-4000-8000-000000000001",
    tenant_id=None,
    channel_id=None,
    source="web",
    kind="user",
    scopes=frozenset({"chat:write"}),
    authentication="account",
)
GUEST = replace(MEMBER, authentication="anonymous")
BOT_USER = PrincipalContext(
    subject_id="3001",
    tenant_id="1001",
    channel_id="2002",
    source="discord",
    kind="workload",
    scopes=frozenset({"chat:write"}),
    authentication="workload",
)
MINE = memory_subject(MEMBER)
OTHER_OWNER = memory_subject(replace(MEMBER, subject_id="user-2"))
NOW = datetime(2026, 12, 3, tzinfo=UTC)
BASE = "/api/v2/me/memory"


class FakeTextStore:
    def __init__(self, memories: list[StoredMemory]) -> None:
        self.rows = {m.memory_id: m for m in memories}

    async def list_page(self, owner, limit, offset):
        mine = sorted(
            (m for m in self.rows.values() if m.owner == owner),
            key=lambda m: -m.created_at,
        )
        return mine[offset : offset + limit]

    async def update_content(self, owner, memory_id, content):
        row = self.rows.get(memory_id)
        if row is None or row.owner != owner:
            return None
        self.rows[memory_id] = StoredMemory(**{**row.__dict__, "content": content})
        return self.rows[memory_id]

    async def delete_for_owner(self, owner, memory_id):
        row = self.rows.get(memory_id)
        if row is None or row.owner != owner:
            return False
        del self.rows[memory_id]
        return True

    async def delete_all_for_owner(self, owner):
        self.rows = {k: m for k, m in self.rows.items() if m.owner != owner}


class FakeFacts:
    def __init__(self, facts: list[MemoryFact]) -> None:
        self.facts = {f.fact_id: f for f in facts}

    async def list_for_owner(self, owner, include_history=False):
        return [
            f
            for f in self.facts.values()
            if f.owner == owner and (include_history or f.is_current)
        ]

    async def delete_for_owner(self, owner):
        self.facts = {k: f for k, f in self.facts.items() if f.owner != owner}

    async def delete_one(self, owner, fact_id):
        fact = self.facts.get(fact_id)
        if fact is None or fact.owner != owner:
            return False
        del self.facts[fact_id]
        return True


def _memory(owner: str, content: str = "Senpai thích mèo", created_at: int = 100) -> StoredMemory:
    return StoredMemory(
        memory_id=str(uuid4()),
        owner=owner,
        conversation_id="thread-1",
        memory_type="user_fact",
        content=content,
        importance_score=0.7,
        created_at=created_at,
        expires_at=None,
    )


def _fact(owner: str, predicate: str, valid_to=None, superseded_by=None) -> MemoryFact:
    return MemoryFact(
        fact_id=uuid4(),
        owner=owner,
        subject="senpai",
        predicate=predicate,
        object="giá trị",
        valid_from=NOW,
        source_message_id=None,
        confidence=1.0,
        created_at=NOW,
        valid_to=valid_to,
        superseded_by=superseded_by,
    )


class Harness:
    def __init__(self, memories: list[StoredMemory], facts: list[MemoryFact]) -> None:
        self.text = FakeTextStore(memories)
        self.facts = FakeFacts(facts)
        self.embedder = MagicMock()
        self.embedder.embed_text = AsyncMock(return_value=[0.5, 0.5])
        self.vectors = MagicMock()
        self.vectors.upsert_memory = AsyncMock()
        self.vectors.delete_points = AsyncMock()
        self.vectors.delete_by_user = AsyncMock()
        self.use_case = ManagePersonalMemoryUseCase(
            self.text, self.embedder, self.vectors, lambda session: self.facts
        )


def _client(harness: Harness, principal: PrincipalContext, monkeypatch) -> TestClient:
    monkeypatch.setattr(settings, "CHAT_V2_ENABLED", True)
    app = FastAPI()
    mount_v2(app)
    app.dependency_overrides[get_current_principal] = lambda: principal
    app.dependency_overrides[get_effective_permissions] = guest_permissions
    app.dependency_overrides[get_manage_personal_memory_use_case] = lambda: harness.use_case
    app.dependency_overrides[get_db_session] = lambda: SimpleNamespace()
    app.dependency_overrides[get_chat_admission_control] = AllowAllAdmission
    return TestClient(app)


def test_list_shows_only_the_callers_memories_newest_first(monkeypatch) -> None:
    old, new = _memory(MINE, "cũ", 100), _memory(MINE, "mới", 200)
    harness = Harness([old, new, _memory(OTHER_OWNER, "của người khác")], [])

    body = _client(harness, MEMBER, monkeypatch).get(f"{BASE}/items").json()

    assert [item["content"] for item in body["items"]] == ["mới", "cũ"]
    assert set(body["items"][0]) == {"id", "type", "content", "importance", "created_at"}


def test_pagination_is_bounded(monkeypatch) -> None:
    harness = Harness([_memory(MINE, f"m{n}", n) for n in range(5)], [])
    client = _client(harness, MEMBER, monkeypatch)

    page = client.get(f"{BASE}/items", params={"limit": 2, "offset": 1}).json()

    assert [item["content"] for item in page["items"]] == ["m3", "m2"]
    assert client.get(f"{BASE}/items", params={"limit": 0}).status_code == 422
    assert client.get(f"{BASE}/items", params={"limit": 101}).status_code == 422
    assert client.get(f"{BASE}/items", params={"offset": -1}).status_code == 422
    assert client.get(f"{BASE}/items", params={"limit": 100}).status_code == 200


def test_edit_updates_text_then_reindexes_the_same_point(monkeypatch) -> None:
    memory = _memory(MINE)
    harness = Harness([memory], [])

    response = _client(harness, MEMBER, monkeypatch).patch(
        f"{BASE}/items/{memory.memory_id}", json={"content": "  Senpai thích chó  "}
    )

    assert response.status_code == 200
    assert response.json()["content"] == "Senpai thích chó"
    assert harness.text.rows[memory.memory_id].content == "Senpai thích chó"
    harness.embedder.embed_text.assert_awaited_once_with("Senpai thích chó", prefix="passage: ")
    upsert = harness.vectors.upsert_memory.await_args.kwargs
    assert upsert["point_id"] == memory.memory_id
    assert upsert["vector"] == [0.5, 0.5]
    assert upsert["payload"].text_content == "Senpai thích chó"


def test_edit_rejects_empty_and_unknown_fields(monkeypatch) -> None:
    memory = _memory(MINE)
    client = _client(Harness([memory], []), MEMBER, monkeypatch)
    url = f"{BASE}/items/{memory.memory_id}"

    assert client.patch(url, json={"content": "   "}).status_code == 422
    assert client.patch(url, json={"content": "x", "importance": 1}).status_code == 422


def test_delete_reaches_postgres_and_qdrant(monkeypatch) -> None:
    memory = _memory(MINE)
    harness = Harness([memory], [])

    response = _client(harness, MEMBER, monkeypatch).delete(f"{BASE}/items/{memory.memory_id}")

    assert response.status_code == 204
    assert memory.memory_id not in harness.text.rows
    harness.vectors.delete_points.assert_awaited_once_with("memories", [memory.memory_id])


def test_another_owners_item_is_404_and_untouched(monkeypatch) -> None:
    foreign = _memory(OTHER_OWNER)
    harness = Harness([foreign], [])
    client = _client(harness, MEMBER, monkeypatch)
    url = f"{BASE}/items/{foreign.memory_id}"

    assert client.patch(url, json={"content": "hack"}).status_code == 404
    assert client.delete(url).status_code == 404
    assert client.delete(f"{BASE}/items/{uuid4()}").status_code == 404
    assert harness.text.rows[foreign.memory_id].content == foreign.content
    harness.embedder.embed_text.assert_not_awaited()
    harness.vectors.upsert_memory.assert_not_awaited()
    harness.vectors.delete_points.assert_not_awaited()


def test_delete_all_clears_only_the_callers_memories_in_both_stores(monkeypatch) -> None:
    foreign = _memory(OTHER_OWNER)
    foreign_fact = _fact(OTHER_OWNER, "job")
    harness = Harness([_memory(MINE), _memory(MINE), foreign], [_fact(MINE, "job"), foreign_fact])

    response = _client(harness, MEMBER, monkeypatch).delete(f"{BASE}/items")

    assert response.status_code == 204
    assert list(harness.text.rows) == [foreign.memory_id]
    harness.vectors.delete_by_user.assert_awaited_once_with("memories", MINE)
    assert list(harness.facts.facts) == [foreign_fact.fact_id]


def test_facts_default_to_current_and_history_shows_validity(monkeypatch) -> None:
    newest = _fact(MINE, "job")
    closed = _fact(MINE, "job", valid_to=NOW, superseded_by=newest.fact_id)
    harness = Harness([], [newest, closed, _fact(OTHER_OWNER, "job")])
    client = _client(harness, MEMBER, monkeypatch)

    current = client.get(f"{BASE}/facts").json()
    history = client.get(f"{BASE}/facts", params={"history": "true"}).json()

    assert [f["id"] for f in current] == [str(newest.fact_id)]
    assert {f["id"] for f in history} == {str(newest.fact_id), str(closed.fact_id)}
    old = next(f for f in history if f["id"] == str(closed.fact_id))
    assert old["valid_to"] is not None
    assert old["superseded_by"] == str(newest.fact_id)


def test_fact_delete_is_scoped_to_the_owner(monkeypatch) -> None:
    mine, foreign = _fact(MINE, "job"), _fact(OTHER_OWNER, "job")
    harness = Harness([], [mine, foreign])
    client = _client(harness, MEMBER, monkeypatch)

    assert client.delete(f"{BASE}/facts/{foreign.fact_id}").status_code == 404
    assert client.delete(f"{BASE}/facts/{mine.fact_id}").status_code == 204
    assert list(harness.facts.facts) == [foreign.fact_id]


def test_guests_get_empty_lists_and_404_on_items(monkeypatch) -> None:
    harness = Harness([_memory(MINE)], [_fact(MINE, "job")])
    client = _client(harness, GUEST, monkeypatch)
    some_id = uuid4()

    assert client.get(f"{BASE}/items").json()["items"] == []
    assert client.get(f"{BASE}/facts").json() == []
    assert client.patch(f"{BASE}/items/{some_id}", json={"content": "x"}).status_code == 404
    assert client.delete(f"{BASE}/items/{some_id}").status_code == 404
    assert client.delete(f"{BASE}/facts/{some_id}").status_code == 404
    assert client.delete(f"{BASE}/items").status_code == 204
    assert len(harness.text.rows) == 1
    harness.vectors.delete_by_user.assert_not_awaited()


def test_a_bot_user_manages_their_own_memory(monkeypatch) -> None:
    """Every non-guest is a member, so a Discord user manages memory like an account (MEM-008)."""
    owner = memory_subject(BOT_USER)
    memory, fact = _memory(owner), _fact(owner, "job")
    harness = Harness([memory], [fact])
    client = _client(harness, BOT_USER, monkeypatch)
    url = f"{BASE}/items/{memory.memory_id}"

    listed = client.get(f"{BASE}/items").json()["items"]
    assert [item["id"] for item in listed] == [memory.memory_id]
    assert [item["id"] for item in client.get(f"{BASE}/facts").json()] == [str(fact.fact_id)]
    assert client.patch(url, json={"content": "mới"}).status_code == 200
    assert client.delete(url).status_code == 204
    assert client.delete(f"{BASE}/facts/{fact.fact_id}").status_code == 204
    assert harness.text.rows == {}
    assert harness.facts.facts == {}


@pytest.mark.parametrize(
    "other",
    [
        replace(BOT_USER, subject_id="3002"),
        replace(BOT_USER, tenant_id="1002"),
        replace(BOT_USER, memory_scope="2001"),
        replace(BOT_USER, tenant_id=None),
    ],
    ids=["another-user", "another-guild", "own-private-channel", "own-direct-message"],
)
def test_a_bot_user_cannot_reach_another_owners_memory(monkeypatch, other) -> None:
    foreign_owner = memory_subject(other)
    memory, fact = _memory(foreign_owner), _fact(foreign_owner, "job")
    harness = Harness([memory], [fact])
    client = _client(harness, BOT_USER, monkeypatch)
    url = f"{BASE}/items/{memory.memory_id}"

    assert client.get(f"{BASE}/items").json()["items"] == []
    assert client.get(f"{BASE}/facts").json() == []
    assert client.patch(url, json={"content": "hack"}).status_code == 404
    assert client.delete(url).status_code == 404
    assert client.delete(f"{BASE}/facts/{fact.fact_id}").status_code == 404
    assert client.delete(f"{BASE}/items").status_code == 204
    assert harness.text.rows == {memory.memory_id: memory}
    assert harness.facts.facts == {fact.fact_id: fact}


def test_flag_off_hides_the_routes(monkeypatch) -> None:
    client = _client(Harness([], []), MEMBER, monkeypatch)
    monkeypatch.setattr(settings, "CHAT_V2_ENABLED", False)

    assert client.get(f"{BASE}/items").status_code == 404
    assert client.get(f"{BASE}/facts").status_code == 404


@pytest.mark.asyncio
async def test_fact_delete_relinks_the_older_fact_before_removing() -> None:
    session = MagicMock()
    session.scalar = AsyncMock(return_value=SimpleNamespace(superseded_by=uuid4()))
    session.execute = AsyncMock()

    assert await SqlAlchemyMemoryFactRepository(session).delete_one("owner", uuid4()) is True

    relink, remove = (str(call.args[0]) for call in session.execute.await_args_list)
    assert relink.startswith("UPDATE memory_facts SET superseded_by")
    assert remove.startswith("DELETE FROM memory_facts")


@pytest.mark.asyncio
async def test_fact_delete_of_a_missing_id_changes_nothing() -> None:
    session = MagicMock()
    session.scalar = AsyncMock(return_value=None)
    session.execute = AsyncMock()

    assert await SqlAlchemyMemoryFactRepository(session).delete_one("owner", uuid4()) is False
    session.execute.assert_not_awaited()
