"""MEM-004/005 structured facts from extraction; MEM-006/007 explicit "remember this"."""

from __future__ import annotations

from dataclasses import replace
from uuid import uuid4

import pytest

from app.application.chat_turns import (
    EVENT_COMPLETED,
    STATUS_MEMORY_CONSENT_REQUIRED,
    AdvancedTurnService,
)
from app.domain.interfaces.explicit_memory import RememberOutcome
from app.domain.interfaces.llm_provider import LLMResponse
from app.domain.services.chisa_voice import MEMORY_CONSENT_REQUIRED
from app.domain.services.fact_ledger import FactLedger
from app.domain.services.memory_extractor import MemoryExtractor
from app.domain.services.remember_intent import MAX_REMEMBER_CHARS, remember_request
from tests.unit.test_chat_turns import Composer, Flow, Threads, _request
from tests.unit.test_memory_facts import _InMemoryFacts

USER = str(uuid4())
MESSAGE_ID = uuid4()


class _Llm:
    def __init__(self, facts: list[dict]) -> None:
        self._facts = facts

    async def generate(self, prompt):
        return LLMResponse(raw_content="{}", parsed={"facts": self._facts})


class _Embedder:
    async def embed_text(self, text, prefix=""):
        return [0.0, 1.0]


class _Vectors:
    def __init__(self) -> None:
        self.points: dict[str, object] = {}

    async def search_by_user(self, **_):
        return []

    async def search_guild_memories(self, **_):
        return []

    async def upsert_memory(self, collection, point_id, vector, payload):
        self.points[(collection, point_id)] = payload


class _Texts:
    def __init__(self) -> None:
        self.saved: dict[str, object] = {}

    async def save(self, memory):
        self.saved[memory.memory_id] = memory


class _Recorder:
    """The real ledger over in-memory rows, as the Postgres recorder wires it."""

    def __init__(self, repository: _InMemoryFacts) -> None:
        self._ledger = FactLedger(repository)

    async def record(self, owner, subject, predicate, object_, source_message_id, confidence):
        await self._ledger.record(owner, subject, predicate, object_, source_message_id, confidence)


class _BrokenRecorder:
    async def record(self, *_):
        raise RuntimeError("database down")


def _item(**changes) -> dict:
    base = {
        "type": "user_fact",
        "content": "Senpai làm việc tại Viettel Software",
        "importance_score": 0.9,
        "fact": {"subject": "Senpai", "predicate": "làm việc tại", "object": "Viettel"},
    }
    return {**base, **changes}


def _extractor(facts, recorder=None, texts=None, vectors=None) -> MemoryExtractor:
    return MemoryExtractor(
        _Llm(facts), _Embedder(), vectors or _Vectors(), text_store=texts, fact_recorder=recorder
    )


async def _extract(extractor, **changes) -> int:
    arguments = {
        "user_id": USER,
        "conversation_id": "conv",
        "history": [],
        "current_user_message": "anh làm ở Viettel Software nhé",
        "current_assistant_reply": "Dạ em nhớ rồi",
        "idempotency_key": "job-1",
        "source_message_id": MESSAGE_ID,
    }
    return await extractor.extract_and_store_batch(**{**arguments, **changes})


async def test_structured_fact_reaches_the_ledger_with_source_and_confidence() -> None:
    repository = _InMemoryFacts()

    await _extract(_extractor([_item()], _Recorder(repository)))

    (fact,) = repository.rows.values()
    assert (fact.owner, fact.subject, fact.predicate, fact.object) == (
        USER, "senpai", "làm việc tại", "Viettel",
    )
    assert fact.source_message_id == MESSAGE_ID
    assert fact.confidence == 0.9


async def test_running_the_same_job_twice_leaves_one_fact_and_one_memory() -> None:
    repository, vectors = _InMemoryFacts(), _Vectors()
    extractor = _extractor([_item()], _Recorder(repository), vectors=vectors)

    await _extract(extractor)
    await _extract(extractor)

    assert len(repository.rows) == 1
    assert len(vectors.points) == 1


async def test_a_changed_object_supersedes_the_earlier_fact() -> None:
    repository = _InMemoryFacts()
    await _extract(_extractor([_item()], _Recorder(repository)))
    moved = _item(fact={"subject": "senpai", "predicate": "làm việc tại", "object": "FPT"})

    await _extract(_extractor([moved], _Recorder(repository)), idempotency_key="job-2")

    current = [fact.object for fact in repository.rows.values() if fact.is_current]
    assert current == ["FPT"]


@pytest.mark.parametrize(
    "bad_fact",
    [
        "not a dict",
        {"subject": "senpai"},
        {"subject": "senpai", "predicate": "có", "object": 5},
        {"subject": "senpai", "predicate": "có", "object": "x" * 500},
        {"subject": "senpai", "predicate": "có email", "object": "nguyen@example.com"},
        {"subject": " ", "predicate": "có", "object": "mèo"},
    ],
)
async def test_a_malformed_fact_never_fails_the_memory_write(bad_fact) -> None:
    repository, vectors = _InMemoryFacts(), _Vectors()
    extractor = _extractor([_item(fact=bad_fact)], _Recorder(repository), vectors=vectors)

    stored = await _extract(extractor)

    assert stored == 1
    assert repository.rows == {}


async def test_a_failing_ledger_does_not_fail_the_memory_write() -> None:
    vectors = _Vectors()

    stored = await _extract(
        _extractor([_item()], _BrokenRecorder(), vectors=vectors), propagate_errors=True
    )

    assert stored == 1
    assert len(vectors.points) == 1


async def test_only_personal_user_facts_feed_the_ledger() -> None:
    repository = _InMemoryFacts()
    story = _item(type="shared_story", content="Senpai gọi Chisa là Chisa-chan nha")
    guild = _item(type="guild_event", content="Server làm giải Valorant tối thứ 7")

    await _extract(_extractor([story, guild], _Recorder(repository)), guild_id="G1")

    assert repository.rows == {}


async def test_explicit_memory_is_stored_in_text_and_index_once() -> None:
    texts, vectors = _Texts(), _Vectors()
    extractor = _extractor([], texts=texts, vectors=vectors)

    for _ in range(2):
        assert await extractor.store_explicit(USER, "conv", "Senpai dị ứng tôm", "turn-1")

    assert len(texts.saved) == len(vectors.points) == 1


async def test_explicit_memory_with_pii_is_not_stored() -> None:
    vectors = _Vectors()
    extractor = _extractor([], vectors=vectors)

    stored = await extractor.store_explicit(USER, "conv", "email anh là nguyen@example.com", "t")

    assert stored is False
    assert vectors.points == {}


@pytest.mark.parametrize(
    ("message", "content"),
    [
        ("em nhớ giúp anh là anh dị ứng tôm", "anh dị ứng tôm"),
        ("Nhớ giúp anh: sinh nhật anh 5/3", "sinh nhật anh 5/3"),
        ("em nhớ là anh thích trà sữa ít đường", "anh thích trà sữa ít đường"),
        ("Nhớ là mai anh thi", "mai anh thi"),
        ("Chisa ơi, hãy nhớ rằng anh ở Hà Nội", "anh ở Hà Nội"),
        ("remember that I prefer dark mode", "I prefer dark mode"),
        ("Please remember I am vegetarian", "I am vegetarian"),
        ("remember: my cat is called Mochi", "my cat is called Mochi"),
        ("don't forget that I start work at nine", "I start work at nine"),
    ],
)
def test_explicit_requests_are_detected(message: str, content: str) -> None:
    assert remember_request(message) == content


@pytest.mark.parametrize(
    "message",
    [
        "nhớ em quá",
        "anh nhớ em nhiều lắm",
        "em nhớ là gì không?",
        "remember me?",
        "I remember that day",
        "nhớ giúp anh",
        "Tacet Field là gì?",
        "",
    ],
)
def test_other_messages_are_not_requests(message: str) -> None:
    assert remember_request(message) is None


def test_a_long_request_is_capped() -> None:
    assert len(remember_request("nhớ là " + "a" * 1000)) == MAX_REMEMBER_CHARS


class _Writer:
    def __init__(self, outcome=RememberOutcome.STORED, error: Exception | None = None) -> None:
        self.outcome, self.error, self.calls = outcome, error, []

    async def remember(self, owner, conversation_id, content, idempotency_key):
        self.calls.append((owner, conversation_id, content, idempotency_key))
        if self.error:
            raise self.error
        return self.outcome


class _CompanionComposer(Composer):
    async def compose_companion(self, question, **context):
        from app.domain.services.knowledge.composer import ComposedAnswer

        return ComposedAnswer("Dạ em nhớ rồi nè", False)


def _turn(writer, **changes):
    threads = Threads()
    service = AdvancedTurnService(
        threads, Flow(), _CompanionComposer(), explicit_memory=writer
    )
    request = replace(_request(message="em nhớ giúp anh là anh dị ứng tôm"), is_guest=False)
    return service, threads, replace(request, **changes)


async def _run(service, request):
    return [event async for event in service.run(request)]


async def test_consented_user_gets_a_synchronous_write_and_a_normal_reply() -> None:
    writer = _Writer()
    service, threads, request = _turn(writer)

    events = await _run(service, request)

    assert writer.calls[0][2:] == ("anh dị ứng tôm", str(request.turn_id))
    assert events[-1].type == EVENT_COMPLETED
    assert threads.turns[0].answer == "Dạ em nhớ rồi nè"


async def test_user_without_consent_gets_no_write_and_a_voice_line() -> None:
    service, threads, request = _turn(_Writer(RememberOutcome.NO_CONSENT))

    events = await _run(service, request)

    assert events[-1].data["response"] == MEMORY_CONSENT_REQUIRED
    assert threads.turns[0].status == STATUS_MEMORY_CONSENT_REQUIRED


async def test_guest_never_reaches_the_writer() -> None:
    writer = _Writer()
    service, threads, request = _turn(writer, is_guest=True)

    await _run(service, request)

    assert writer.calls == []
    assert threads.turns[0].status == STATUS_MEMORY_CONSENT_REQUIRED


async def test_a_failing_write_still_answers() -> None:
    service, threads, request = _turn(_Writer(error=RuntimeError("qdrant down")))

    await _run(service, request)

    assert threads.turns[0].answer == "Dạ em nhớ rồi nè"


async def test_an_ordinary_message_does_not_touch_the_writer() -> None:
    writer = _Writer()
    service, _, request = _turn(writer, message="Chào em")

    await _run(service, request)

    assert writer.calls == []
