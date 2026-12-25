"""Test doubles shared by several test files; variants that behave differently stay separate."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

from app.application.chat_turns import ChatTurnService
from app.domain.interfaces.llm_provider import LLMResponse
from app.domain.interfaces.observability import NoopOperationalTelemetry
from app.domain.models.thread import Thread


class RecordingTelemetry(NoopOperationalTelemetry):
    def __init__(self) -> None:
        self.counts: list[tuple] = []
        self.observed: list[tuple] = []
        self.gauges: list[tuple] = []

    def count(self, signal, dimensions, amount=1):
        self.counts.append((signal, dimensions, amount))

    def observe(self, signal, value_seconds, dimensions):
        self.observed.append((signal, value_seconds, dimensions))

    def set_gauge(self, signal, value, dimensions):
        self.gauges.append((signal, value, dimensions))

    def outcome_counts(self) -> list[tuple]:
        return [(signal, dimensions.outcome, amount) for signal, dimensions, amount in self.counts]

    def outcomes(self) -> list:
        return [dimensions.outcome for _, dimensions, _ in self.counts]

    @property
    def counted(self) -> list[tuple]:
        return [(signal, dimensions) for signal, dimensions, _ in self.counts]


class MemoryTextCache:
    """A string cache; set `broken` to make every read and write fail like a lost Redis."""

    def __init__(self, broken: bool = False) -> None:
        self.values: dict[str, str] = {}
        self.ttls: dict[str, int | None] = {}
        self.broken = broken

    async def get(self, key):
        self._check()
        return self.values.get(key)

    async def set(self, key, value, ttl=None):
        self._check()
        self.values[key] = value
        self.ttls[key] = ttl

    async def delete(self, key):
        self.values.pop(key, None)

    def _check(self) -> None:
        if self.broken:
            raise ConnectionError("redis down")


class YieldingTextCache(MemoryTextCache):
    """Gives up the event loop on write, so concurrent turns can interleave there."""

    async def set(self, key, value, ttl=None):
        await asyncio.sleep(0)
        await super().set(key, value, ttl)


class MemoryJsonCache:
    def __init__(self) -> None:
        self.store: dict[str, Any] = {}

    async def get_json(self, key):
        return self.store.get(key)

    async def set_json(self, key, value, ttl=None):
        self.store[key] = value


class ResponseLlm:
    """Answers every call with the same structured reply, as the gateway returns it."""

    def __init__(self, parsed) -> None:
        self.parsed = parsed
        self.prompts: list = []

    @property
    def calls(self) -> int:
        return len(self.prompts)

    @property
    def last_prompt(self):
        return self.prompts[-1] if self.prompts else None

    async def generate(self, prompt):
        self.prompts.append(prompt)
        return LLMResponse(raw_content="{}", parsed=self.parsed)


class ParsedLlm:
    """Like `ResponseLlm` for callers that read only `parsed`; can fail or act during the call."""

    def __init__(
        self,
        parsed=None,
        error: Exception | None = None,
        during: Callable[[], None] | None = None,
    ) -> None:
        self.parsed = parsed
        self.error = error
        self.during = during
        self.prompts: list = []

    async def generate(self, prompt):
        self.prompts.append(prompt)
        if self.during:
            self.during()
        if self.error:
            raise self.error
        return SimpleNamespace(parsed=self.parsed)


class RecordingCommit:
    """Records what a turn asks the atomic commit to do; stores nothing."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.remembered: list[bool] = []
        self.summarized: list[int | None] = []

    async def commit(self, record, owner, sentiment, *, remember=False, summary_version=None):
        self.calls.append((record, owner, sentiment))
        self.remembered.append(remember)
        self.summarized.append(summary_version)
        return True


class SavingCommit(RecordingCommit):
    """Stores the turn and keeps the emotion it moved, as the Postgres commit does (EMO-003)."""

    def __init__(self, threads) -> None:
        super().__init__()
        self.threads = threads
        self.sentiments: list[tuple] = []

    async def commit(self, record, owner, sentiment, **options):
        await super().commit(record, owner, sentiment, **options)
        stored = await self.threads.save_turn(record) is not False
        if stored and sentiment:
            self.sentiments.append((owner, sentiment))
        return stored


def turn_service(threads, flow, composer, *, commit=None, **options) -> ChatTurnService:
    """A turn service whose commit, unless given, saves into `threads`."""
    return ChatTurnService(
        threads, flow, composer, commit=commit or SavingCommit(threads), **options
    )


class RecordingTurns:
    """A turn service that only records the requests a route hands it."""

    def __init__(self) -> None:
        self.requests: list = []

    async def run(self, request):
        self.requests.append(request)
        return
        yield


class NoCeilings:
    async def get(self, guild_id, channel_id):
        return None


class NoAccounts:
    """No web account exists, so the workload boundary lets every Discord owner through."""

    async def ensure_workload_target_allowed(self, *_args):
        return None


class StatelessThreads:
    """Opens any thread and keeps the saved turns, but never replays them as history."""

    def __init__(self) -> None:
        self.turns: list = []

    async def create(self, owner, channel, mode, *, is_guest=False):
        return Thread(uuid4(), owner, channel, mode, None, datetime.now(UTC))

    async def get_or_create(self, thread_id, owner, channel, mode, *, is_guest=False):
        return Thread(thread_id, owner, channel, mode, None, datetime.now(UTC))

    async def find_turn(self, *_):
        return None

    async def save_turn(self, record) -> None:
        self.turns.append(record)

    async def recent_turns(self, *_, **__):
        return []


class StubThreads:
    """Serves one optional stored thread to the routes and records whose turns were read."""

    def __init__(self, owned=None) -> None:
        self.owned = owned
        self.turn_reads: list = []

    async def get(self, thread_id, owner):
        return self.owned

    async def list_for(self, owner, limit):
        return []

    async def recent_turns(self, thread_id, limit):
        self.turn_reads.append(thread_id)
        return []


class RecordingQueue:
    def __init__(self) -> None:
        self.jobs: list = []

    async def enqueue(self, session, submission) -> uuid.UUID:
        self.jobs.append(submission)
        return uuid.uuid4()


class CountingSession:
    """Stands in for the DB session; counts the commits made on it."""

    def __init__(self) -> None:
        self.commits = 0

    async def commit(self) -> None:
        self.commits += 1


class NoopSession(CountingSession):
    """A session that can also be opened as a context manager."""

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc) -> None:
        return None


class RowcountSession:
    """Stands in for an AsyncSession; the result of every statement is a fixed rowcount."""

    def __init__(self, rowcount: int = 1, error: Exception | None = None) -> None:
        self.rowcount = rowcount
        self.error = error
        self.statements: list = []
        self.committed = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc) -> None:
        return None

    async def execute(self, statement):
        self.statements.append(statement)
        if self.error:
            raise self.error
        return SimpleNamespace(rowcount=self.rowcount)

    async def commit(self) -> None:
        self.committed = True


class StatesInventory:
    def __init__(self, states: dict) -> None:
        self.states = states

    @classmethod
    def of(cls, *states) -> StatesInventory:
        return cls({state.page_id: state for state in states})

    async def load(self):
        return dict(self.states)
