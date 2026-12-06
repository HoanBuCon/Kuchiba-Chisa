"""The weekly reflection updates milestones for consenting members only (MEM-010)."""

import asyncio
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from app.domain.interfaces.core_memory_consolidation import ConsolidationState
from app.domain.interfaces.memory_reflection import ReflectionInputs
from app.domain.models.background_job import BackgroundJobType, ClaimedBackgroundJob
from app.domain.services.core_memory import MAX_ITEM_CHARS, MAX_ITEMS
from app.domain.services.memory_reflection import REFLECTION_WINDOW_SECONDS, MemoryReflector
from app.infrastructure.background.job_handlers import DurableJobPayloadError
from app.infrastructure.background.memory_reflection_handler import (
    MemoryReflectionJobHandler,
    MemoryReflectionScheduler,
    iso_week_label,
    reflection_job,
)
from app.infrastructure.database.repositories.reflection_input_source import (
    MAX_MEMORIES,
    PostgresReflectionInputSource,
)

USER = uuid.uuid4()
NOW = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)
GOOD = "Lan dau ke ve noi so hai cua minh"


class Store:
    def __init__(self, content=None, version=None, owned=None) -> None:
        self.content = content or {}
        self.version = version
        self.owned = owned or {}
        self.through = 777
        self.commits = 0
        self.last_through = None

    async def load(self, owner):
        return ConsolidationState(dict(self.content), self.version, self.through, dict(self.owned))

    async def commit(
        self, owner, *, expected_version, content, job_owned, consolidated_through, boundary_ids
    ):
        if self.version != expected_version:
            return False
        if content is not None:
            self.content = dict(content)
            self.version = (self.version or 0) + 1
        self.owned = dict(job_owned)
        self.last_through = consolidated_through
        self.commits += 1
        return True


class Source:
    def __init__(self, inputs=None) -> None:
        self.inputs = inputs if inputs is not None else ReflectionInputs(memories=["a memory"])
        self.requested = []

    async def load(self, owner, since):
        self.requested.append((owner, since))
        return self.inputs


class Llm:
    def __init__(self, parsed=None) -> None:
        self.parsed = parsed if parsed is not None else {"add": [GOOD], "retire": []}
        self.prompts = []

    async def generate(self, prompt):
        self.prompts.append(prompt)
        return SimpleNamespace(parsed=self.parsed)


class Consent:
    def __init__(self, allowed=True) -> None:
        self.allowed = allowed
        self.calls = 0

    async def ensure_consent(self, principal_id):
        self.calls += 1
        if not self.allowed:
            raise DurableJobPayloadError("long-term memory consent is not active")
        return str(principal_id)


def _handler(store, llm=None, source=None, consent=None):
    reflector = MemoryReflector(llm or Llm(), store, source or Source())
    return MemoryReflectionJobHandler(
        consent or Consent(), reflector, clock=lambda: NOW.timestamp()
    )


def _job(user_id=USER, principal=USER):
    submission = reflection_job(user_id, NOW)
    return ClaimedBackgroundJob(
        job_id=uuid.uuid4(),
        job_type=BackgroundJobType.MEMORY_REFLECTION,
        idempotency_key=submission.idempotency_key,
        payload=submission.payload,
        payload_version=1,
        principal_id=principal,
        tenant_id=None,
        attempt_count=1,
        max_attempts=3,
        lease_owner="w",
        lease_token=uuid.uuid4(),
        lease_expires_at=None,
    )


async def test_job_writes_a_milestone_for_a_consenting_member() -> None:
    store = Store()
    source = Source()

    await _handler(store, source=source).handle(_job())

    assert store.content["milestones"] == [GOOD]
    assert store.owned["milestones"] == [GOOD]
    assert source.requested == [(str(USER), int(NOW.timestamp()) - REFLECTION_WINDOW_SECONDS)]


async def test_reflection_leaves_the_consolidation_watermark_alone() -> None:
    store = Store()

    await _handler(store).handle(_job())

    assert store.last_through == 777


async def test_member_with_memory_off_is_skipped_without_llm_or_write() -> None:
    store, llm = Store(), Llm()

    await _handler(store, llm, consent=Consent(allowed=False)).handle(_job())

    assert llm.prompts == []
    assert store.commits == 0


async def test_consent_withdrawn_after_enqueue_is_checked_at_run_time() -> None:
    store, llm, consent = Store(), Llm(), Consent()
    job = _job()
    consent.allowed = False  # the member turned memory off after the job was queued

    await _handler(store, llm, consent=consent).handle(job)

    assert consent.calls == 1
    assert llm.prompts == []
    assert store.content == {}


async def test_unknown_principal_such_as_a_guest_is_skipped() -> None:
    # Guests have no user row, so the consent reader refuses them like a member with memory off.
    store, llm = Store(), Llm()

    await _handler(store, llm, consent=Consent(allowed=False)).handle(_job())

    assert store.commits == 0


async def test_payload_for_another_person_is_rejected() -> None:
    with pytest.raises(DurableJobPayloadError):
        await _handler(Store()).handle(_job(user_id=uuid.uuid4()))


async def test_quiet_week_costs_no_llm_call() -> None:
    llm = Llm()

    await _handler(Store(), llm, Source(ReflectionInputs())).handle(_job())

    assert llm.prompts == []


async def test_output_stays_within_the_core_memory_budget() -> None:
    adds = [f"Moc quan he so {index} voi noi dung du dai" for index in range(MAX_ITEMS * 2)]
    adds += ["x" * (MAX_ITEM_CHARS + 1), "tiny", "Email la someone@example.com nhe"]
    store = Store()

    await _handler(store, Llm({"add": adds, "retire": []})).handle(_job())

    milestones = store.content["milestones"]
    assert len(milestones) == MAX_ITEMS
    assert all(len(item) <= MAX_ITEM_CHARS for item in milestones)
    assert not any("@" in item for item in milestones)


async def test_the_persons_own_milestones_are_never_retired_or_replaced() -> None:
    store = Store({"milestones": ["Minh tu viet ra moc nay"]}, version=1)
    llm = Llm({"add": [GOOD], "retire": ["Minh tu viet ra moc nay"]})

    await _handler(store, llm).handle(_job())

    assert store.content["milestones"] == ["Minh tu viet ra moc nay", GOOD]


async def test_it_retires_only_what_it_wrote_and_other_fields_stay() -> None:
    content = {"nickname": "Bé", "preferences": ["Thich ca phe muoi"], "milestones": [GOOD]}
    store = Store(content, version=1, owned={"milestones": [GOOD]})

    await _handler(store, Llm({"add": [], "retire": [GOOD]})).handle(_job())

    assert store.content["milestones"] == []
    assert store.content["nickname"] == "Bé"
    assert store.content["preferences"] == ["Thich ca phe muoi"]


async def test_second_run_in_a_week_adds_no_duplicate() -> None:
    store = Store()
    handler = _handler(store)

    await handler.handle(_job())
    await handler.handle(_job())

    assert store.content["milestones"] == [GOOD]


async def test_a_lost_race_with_a_hand_edit_is_a_quiet_no_op() -> None:
    store = Store(version=1)
    reflector = MemoryReflector(Llm(), store, Source())
    original_load = store.load

    async def load_then_edit(owner):
        state = await original_load(owner)
        store.version = 2
        return state

    store.load = load_then_edit
    handler = MemoryReflectionJobHandler(Consent(), reflector, clock=lambda: NOW.timestamp())

    await handler.handle(_job())

    assert store.commits == 0


def test_prompt_never_carries_a_pii_like_value() -> None:
    llm, store = Llm(), Store()
    source = Source(ReflectionInputs(memories=["mail me at someone@example.com"]))

    asyncio.run(MemoryReflector(llm, store, source).reflect("u", 0))

    assert "someone@example.com" not in llm.prompts[0].user_message


def test_job_key_is_stable_within_an_iso_week_and_changes_next_week() -> None:
    monday = datetime(2026, 11, 30, 0, 0, tzinfo=UTC)
    sunday = datetime(2026, 12, 6, 23, 59, tzinfo=UTC)
    next_monday = datetime(2026, 12, 7, 0, 0, tzinfo=UTC)

    keys = [reflection_job(USER, at).idempotency_key for at in (monday, sunday, next_monday)]

    assert keys[0] == keys[1] != keys[2]
    assert iso_week_label(monday) == "2026-W49"
    assert reflection_job(USER, monday).payload == {"user_id": str(USER), "iso_week": "2026-W49"}
    assert reflection_job(uuid.uuid4(), monday).idempotency_key != keys[0]


class Scalars:
    def __init__(self, rows) -> None:
        self.rows = rows

    def all(self):
        return list(self.rows)


class Session:
    def __init__(self, members) -> None:
        self.members = members
        self.commits = 0
        self.statements = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def scalars(self, statement):
        self.statements.append(statement)
        return Scalars(self.members)

    async def commit(self):
        self.commits += 1


class Queue:
    def __init__(self) -> None:
        self.jobs = []

    async def enqueue(self, session, submission):
        self.jobs.append(submission)
        return uuid.uuid4()


def _scheduler(session, queue, enabled=True):
    return MemoryReflectionScheduler(
        lambda: session, queue, enabled=enabled, interval_seconds=60.0, clock=lambda: NOW
    )


async def test_disabled_setting_enqueues_nothing() -> None:
    session, queue = Session([USER]), Queue()

    offered = await _scheduler(session, queue, enabled=False).enqueue_week()
    await asyncio.wait_for(_scheduler(session, queue, enabled=False).run(asyncio.Event()), 1)

    assert offered == 0
    assert queue.jobs == []
    assert session.statements == []


async def test_enabled_scheduler_queues_one_job_per_member_for_the_week() -> None:
    other = uuid.uuid4()
    session, queue = Session([USER, other]), Queue()

    offered = await _scheduler(session, queue).enqueue_week()

    assert offered == 2
    assert {job.principal_id for job in queue.jobs} == {USER, other}
    assert {job.idempotency_key.rsplit(":", 1)[1] for job in queue.jobs} == {"2026-W49"}
    assert session.commits == 1


def test_member_query_excludes_members_who_turned_memory_off() -> None:
    from sqlalchemy.dialects import postgresql

    session = Session([])
    asyncio.run(_scheduler(session, Queue()).enqueue_week())
    sql = str(session.statements[0].compile(dialect=postgresql.dialect()))

    assert "long_term_memory_enabled" in sql
    assert "retention_days IS NOT NULL" in sql
    assert "is_active" in sql


class _OldestFirstSource:
    def __init__(self, memories) -> None:
        self.memories = memories
        self.asked_limit = None

    async def list_user_memories_since(self, user_id, created_at_from, limit):
        self.asked_limit = limit
        return self.memories[:limit]


class _EmptySession:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def scalars(self, _query):
        return []


def test_input_source_keeps_the_newest_memories_in_chronological_order(monkeypatch) -> None:
    from app.domain.interfaces.core_memory_consolidation import EpisodicMemory
    from app.infrastructure.database.repositories import reflection_input_source as module

    class _NoFacts:
        def __init__(self, _session) -> None: ...

        async def list_for_owner(self, _owner):
            return []

    monkeypatch.setattr(module, "SqlAlchemyMemoryFactRepository", _NoFacts)
    total = MAX_MEMORIES + 5
    memories = [EpisodicMemory(id=str(i), text=f"m{i}", created_at=1000 + i) for i in range(total)]
    source = _OldestFirstSource(memories)
    reader = PostgresReflectionInputSource(lambda: _EmptySession(), source)

    inputs = asyncio.run(reader.load("owner", 0))

    assert inputs.memories == [f"m{i}" for i in range(5, total)]
