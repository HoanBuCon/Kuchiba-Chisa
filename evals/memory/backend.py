"""What the memory suite needs from a chat system: the real HTTP API, or an offline stand-in."""

from __future__ import annotations

import asyncio
import hashlib
from dataclasses import dataclass, field
from typing import Protocol
from uuid import UUID, uuid4

import httpx
import jwt

from app.application.security.memory_subject import guild_member_key
from app.shared.utils.user_identity import normalize_user_id
from evals.memory.credentials import (
    SigningRefusedError,
    WorkloadSigner,
    is_local_base_url,
)
from evals.memory.dataset import DM_GUILD, Actor, ActorKind, Scenario
from evals.memory.jobs import JobProbe, SettleOutcome, extraction_key, wait_until_settled
from evals.targets import HttpChatV2Target, TargetError

CLEAR_ATTEMPTS = 5
CLEAR_RETRY_SECONDS = 2.0
ID_HEX_CHARS = 12
DRY_RUN_ANSWER = "Dạ Senpai, em nghe đây~"


class BackendError(RuntimeError):
    """The system under test failed a step; the scenario cannot continue."""


class MemoryBackend(Protocol):
    async def begin(self, run_id: str, scenario: Scenario) -> None: ...

    async def say(self, actor: str, session: int, message: str) -> str: ...

    async def settle(self, actor: str) -> SettleOutcome: ...

    async def clear(self, actor: str) -> None: ...

    async def disable_memory(self, actor: str) -> None: ...

    async def memory_enabled(self, actor: str) -> bool: ...

    async def close(self) -> None: ...


@dataclass
class _Identity:
    actor: Actor
    guild_id: str | None = None
    user_id: str | None = None
    private_channel: str | None = None
    guest_token: str | None = None
    guest_subject: str | None = None
    # Guests open one thread per session; members get theirs from the channel.
    guest_threads: dict[int, str] = field(default_factory=dict)
    pending: list[tuple[str, str]] = field(default_factory=list)


def fresh_id(run_id: str, scenario_id: str, label: str) -> str:
    """A throwaway Discord-like id, unique per run and scenario so no memory carries over."""
    digest = hashlib.sha256(f"{run_id}:{scenario_id}:{label}".encode()).hexdigest()
    return f"ev{digest[:ID_HEX_CHARS]}"


def fresh_channel_id(run_id: str, scenario_id: str, label: str) -> str:
    """Numeric like a Discord channel, because Core accepts no other memory scope."""
    return str(int(fresh_id(run_id, scenario_id, label)[len("ev") :], 16))


def memory_key(guild_id: str | None, user_id: str, private_channel: str | None = None) -> str:
    """The bot sends no tenant for a direct message, so its owner is the user alone."""
    if guild_id is None:
        return user_id
    return guild_member_key(guild_id, user_id, private_channel)


class _Wire(HttpChatV2Target):
    """Reuses the golden target's session and turn plumbing without its one-case-one-thread loop."""

    async def guest_session(self) -> tuple[str, str]:
        token = await self._anonymous_token()
        subject = jwt.decode(token, options={"verify_signature": False})["sub"]
        return token, str(subject)

    async def post_turn(
        self, headers: dict[str, str], message: str, thread_id: str | None
    ) -> tuple[str, str, str]:
        """Returns (answer, thread id, turn id) of one completed turn."""
        body = {"message": message, "turn_id": str(uuid4())}
        if thread_id:
            body["thread_id"] = thread_id
        events = await self._turn(body, headers)
        answer = self._observation(events, 0.0).answer
        started = next((str(d["thread_id"]) for e, d in events if e == "turn.started"), "")
        if not started:
            raise TargetError("turn.started carried no thread id")
        return answer, started, body["turn_id"]

    async def request(
        self, method: str, path: str, headers: dict[str, str], body: dict[str, object] | None = None
    ) -> httpx.Response:
        try:
            response = await self._client.request(method, path, headers=headers, json=body)
            response.raise_for_status()
        except httpx.HTTPError as error:
            raise TargetError(f"{method} {path}: {type(error).__name__}") from error
        return response


class HttpMemoryBackend:
    """Members are Discord workload principals (guild, user); guests are anonymous web sessions."""

    def __init__(
        self,
        wire: _Wire,
        signer: WorkloadSigner,
        jobs: JobProbe,
        clear_retry_seconds: float = CLEAR_RETRY_SECONDS,
    ) -> None:
        self._wire = wire
        self._signer = signer
        self._jobs = jobs
        self._clear_wait = clear_retry_seconds
        self._actors: dict[str, _Identity] = {}

    @classmethod
    def over(
        cls, client: httpx.AsyncClient, signer: WorkloadSigner, jobs: JobProbe
    ) -> HttpMemoryBackend:
        if not is_local_base_url(str(client.base_url)):
            raise SigningRefusedError("signed requests only go to a local development host")
        return cls(_Wire(client), signer, jobs)

    async def begin(self, run_id: str, scenario: Scenario) -> None:
        self._actors = {}
        for label, actor in scenario.actors.items():
            identity = _Identity(actor)
            if actor.kind is ActorKind.MEMBER:
                if actor.guild != DM_GUILD:
                    identity.guild_id = fresh_id(run_id, scenario.id, f"guild-{actor.guild}")
                identity.user_id = fresh_id(run_id, scenario.id, f"user-{actor.user}")
                if actor.private:
                    identity.private_channel = fresh_channel_id(
                        run_id, scenario.id, f"private-{actor.guild}-{actor.private}"
                    )
            else:
                identity.guest_token, identity.guest_subject = await self._guest(label)
            self._actors[label] = identity

    async def _guest(self, label: str) -> tuple[str, str]:
        try:
            return await self._wire.guest_session()
        except TargetError as error:
            raise BackendError(f"guest session for {label}: {error}") from error

    def _headers(self, identity: _Identity, session: int) -> dict[str, str]:
        if identity.actor.kind is ActorKind.GUEST:
            return {"Authorization": f"Bearer {identity.guest_token}"}
        if identity.user_id is None:
            raise BackendError("member identity was not opened")
        # A Private channel is one channel, so its sessions share it.
        channel = identity.private_channel or f"{identity.guild_id or identity.user_id}-s{session}"
        token = self._signer.mint(
            user_id=identity.user_id,
            guild_id=identity.guild_id,
            channel_id=channel,
            memory_scope=identity.private_channel,
        )
        return {"Authorization": f"Bearer {token}"}

    def _principal(self, identity: _Identity) -> UUID:
        if identity.actor.kind is ActorKind.GUEST:
            return normalize_user_id(str(identity.guest_subject))
        key = memory_key(identity.guild_id, str(identity.user_id), identity.private_channel)
        return normalize_user_id(key)

    async def say(self, actor: str, session: int, message: str) -> str:
        identity = self._actors[actor]
        thread = identity.guest_threads.get(session)
        try:
            answer, thread_id, turn_id = await self._wire.post_turn(
                self._headers(identity, session), message, thread
            )
        except TargetError as error:
            raise BackendError(str(error)) from error
        if identity.actor.kind is ActorKind.GUEST:
            identity.guest_threads[session] = thread_id
        identity.pending.append((thread_id, turn_id))
        return answer

    async def settle(self, actor: str) -> SettleOutcome:
        identity = self._actors[actor]
        keys = [extraction_key(thread, turn) for thread, turn in identity.pending]
        identity.pending = []
        if not keys:
            return SettleOutcome(turns=0, queued=0, succeeded=0)
        return await wait_until_settled(self._jobs, self._principal(identity), keys)

    async def clear(self, actor: str) -> None:
        identity = self._actors[actor]
        headers = self._headers(identity, 0)
        for attempt in range(CLEAR_ATTEMPTS):
            try:
                response = await self._wire.request("DELETE", "/api/v2/me/channel-memory", headers)
            except TargetError as error:
                raise BackendError(str(error)) from error
            if response.status_code == httpx.codes.NO_CONTENT:
                return
            if attempt + 1 < CLEAR_ATTEMPTS:
                await asyncio.sleep(self._clear_wait)
        raise BackendError("the erasure stayed pending after every retry")

    async def disable_memory(self, actor: str) -> None:
        identity = self._actors[actor]
        try:
            await self._wire.request(
                "PUT",
                "/api/v2/me/preferences",
                self._headers(identity, 0),
                {"memory_enabled": False},
            )
        except TargetError as error:
            raise BackendError(str(error)) from error

    async def memory_enabled(self, actor: str) -> bool:
        identity = self._actors[actor]
        try:
            response = await self._wire.request(
                "GET", "/api/v2/me/preferences", self._headers(identity, 0)
            )
        except TargetError as error:
            raise BackendError(str(error)) from error
        return bool(response.json()["memory_enabled"])

    async def close(self) -> None:
        return None


class DryRunBackend:
    """Offline stand-in: canned answers, members have memory on, guests never queue a job."""

    def __init__(self) -> None:
        self._kinds: dict[str, ActorKind] = {}
        self._pending: dict[str, int] = {}
        self._enabled: dict[str, bool] = {}

    async def begin(self, run_id: str, scenario: Scenario) -> None:
        self._kinds = {label: actor.kind for label, actor in scenario.actors.items()}
        self._pending = dict.fromkeys(self._kinds, 0)
        self._enabled = {label: kind is ActorKind.MEMBER for label, kind in self._kinds.items()}

    async def say(self, actor: str, session: int, message: str) -> str:
        self._pending[actor] += 1
        return DRY_RUN_ANSWER

    async def settle(self, actor: str) -> SettleOutcome:
        pending, self._pending[actor] = self._pending[actor], 0
        queued = pending if self._enabled[actor] else 0
        return SettleOutcome(turns=pending, queued=queued, succeeded=queued)

    async def clear(self, actor: str) -> None:
        return None

    async def disable_memory(self, actor: str) -> None:
        self._enabled[actor] = False

    async def memory_enabled(self, actor: str) -> bool:
        return self._enabled[actor]

    async def close(self) -> None:
        return None
