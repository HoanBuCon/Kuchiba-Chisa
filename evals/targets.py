"""Systems under evaluation; each turns a golden case into one observed final answer."""

from __future__ import annotations

import asyncio
import json
import re
import time
from dataclasses import dataclass, field, replace
from typing import Protocol
from uuid import uuid4

import httpx

from evals.dataset import GoldenCase

# v1 evidence ids embed the wiki page id: raw_wiki:<pageid>:<revid>:<hash>:chunk:<n>.
# Each case opens an anonymous session, which the server rate-limits per IP (SEC-AUTH); waiting
# out a 429 keeps a fast run from turning into session errors instead of scores.
SESSION_RATE_LIMIT_RETRIES = 8
SESSION_RETRY_FALLBACK_SECONDS = 6.0
# Only these end a line in SSE; `str.splitlines` would also cut a reply at U+2028.
_SSE_LINE_END = re.compile(r"\r\n|\r|\n")
_RAW_WIKI_PAGE = re.compile(r"^raw_wiki:(\d+):")
# v2 ids: wiki:<pageid>:<hash> for chunks, kb:<version>:<table>:<pageid> for lookups.
_V2_PAGE = re.compile(r"^wiki:(\d+):|^kb:[^:]+:[^:]+:(\d+)$")
_ABSTAINED_STATUSES = frozenset(
    {"no_evidence", "invalid_output", "output_leakage", "input_blocked"}
)
STATUS_INTERRUPTED = "interrupted"


class TargetError(Exception):
    """The target failed to produce an answer for a case."""


class UnsupportedCaseError(Exception):
    """The target cannot run this case shape (for example multi-session memory)."""


@dataclass(frozen=True)
class Observation:
    answer: str
    # Page ids in rank order; empty when the target does not expose evidence.
    evidence_pages: tuple[int, ...] = ()
    abstained: bool | None = None
    latency_ms: float | None = None
    llm_calls: int | None = None
    cost_usd: float | None = None
    # (tool, status) of every `agent.step` event; None when the target exposes no step events.
    steps: tuple[tuple[str, str], ...] | None = None
    # True when the turn stopped to ask the user (AGT-008); None when the target cannot say.
    interrupted: bool | None = None
    raw: dict[str, object] = field(default_factory=dict)


class EvalTarget(Protocol):
    name: str

    async def answer(self, case: GoldenCase) -> Observation: ...


def pages_from_evidence_ids(evidence_ids: list[str]) -> tuple[int, ...]:
    """Map evidence ids to wiki page ids, keeping first-seen order and dropping duplicates."""
    pages: list[int] = []
    for evidence_id in evidence_ids:
        match = _RAW_WIKI_PAGE.match(evidence_id)
        if match and int(match.group(1)) not in pages:
            pages.append(int(match.group(1)))
    return tuple(pages)


class HttpChatTarget:
    """Chisa v1 public chat API, one fresh anonymous principal per case so memory never leaks."""

    name = "chisa-v1-http"

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    async def answer(self, case: GoldenCase) -> Observation:
        if case.sessions > 1:
            raise UnsupportedCaseError("anonymous sessions cannot span multiple conversations")
        headers = {"Authorization": f"Bearer {await self._anonymous_token()}"}
        payload: dict[str, object] = {}
        latency_ms = 0.0
        for turn in case.turns:
            started = time.perf_counter()
            payload = await self._post("/api/v1/chat", {"message": turn.message}, headers)
            latency_ms = (time.perf_counter() - started) * 1000
        raw_citations = payload.get("citations")
        citations = [str(item) for item in raw_citations] if isinstance(raw_citations, list) else []
        return Observation(
            answer=str(payload.get("response", "")),
            evidence_pages=pages_from_evidence_ids(citations),
            latency_ms=latency_ms,
            raw={"citations": citations},
        )

    async def _anonymous_token(self) -> str:
        payload = await self._post("/api/v1/auth/anonymous-session", None, {})
        return str(payload["access_token"])

    async def _post(
        self, path: str, body: dict[str, str] | None, headers: dict[str, str]
    ) -> dict[str, object]:
        try:
            response = await self._client.post(path, json=body, headers=headers)
            response.raise_for_status()
        except httpx.HTTPError as error:
            raise TargetError(f"{path}: {type(error).__name__}") from error
        payload: dict[str, object] = response.json()
        return payload


def pages_from_v2_events(evidence_ids: list[str]) -> tuple[int, ...]:
    pages: list[int] = []
    for evidence_id in evidence_ids:
        match = _V2_PAGE.match(evidence_id)
        page = int(match.group(1) or match.group(2)) if match else None
        if page is not None and page not in pages:
            pages.append(page)
    return tuple(pages)


@dataclass(frozen=True)
class SentTurn:
    turn_id: str
    events: list[tuple[str, dict[str, object]]]


def parse_sse(text: str) -> list[tuple[str, dict[str, object]]]:
    """One (event, payload) per blank-line delimited block; its data lines form one JSON text."""
    events: list[tuple[str, dict[str, object]]] = []
    event = ""
    data: list[str] = []
    # The added blank line closes a last event the stream did not terminate.
    for line in [*_SSE_LINE_END.split(text), ""]:
        name, _, value = line.partition(":")
        if name == "event":
            event = value.removeprefix(" ")
        elif name == "data":
            data.append(value.removeprefix(" "))
        elif not line:
            if data:
                events.append((event, json.loads("\n".join(data))))
            event, data = "", []
    return events


class HttpChatV2Target:
    """`/api/v2/chat/turns`, one thread per case, reading the server's own abstention status."""

    name = "chisa-v2-http"

    def __init__(
        self,
        client: httpx.AsyncClient,
        *,
        bearer_token: str | None = None,
        mode_override: str | None = None,
    ) -> None:
        self._client = client
        # A caller-supplied token (for example a Chia-con account) replaces the anonymous guest.
        self._bearer_token = bearer_token
        # Sent as the API's own `mode_override` field (MODE-002); None keeps the server default.
        self._mode_override = mode_override
        if mode_override:
            self.name = f"{self.name}-{mode_override}"

    async def answer(self, case: GoldenCase) -> Observation:
        if case.sessions > 1:
            raise UnsupportedCaseError("anonymous sessions cannot span multiple conversations")
        headers = {"Authorization": f"Bearer {self._bearer_token or await self.anonymous_token()}"}
        thread_id: object = None
        events: list[tuple[str, dict[str, object]]] = []
        latencies_ms: list[float] = []
        turn_ids: list[str] = []
        for turn in case.turns:
            started = time.perf_counter()
            sent = await self.send_turn(headers, turn.message, thread_id)
            latencies_ms.append((time.perf_counter() - started) * 1000)
            events = sent.events
            turn_ids.append(sent.turn_id)
            thread_id = next((d["thread_id"] for e, d in events if e == "turn.started"), thread_id)
        # The scored latency stays the last turn's; the others are kept for reading.
        observation = self.observe(events, latencies_ms[-1])
        # The ids let a wrapper look up what the server stored for these turns (COST-001).
        raw = {
            **observation.raw,
            "thread_id": str(thread_id),
            "turn_ids": turn_ids,
            "turn_latencies_ms": latencies_ms,
        }
        return replace(observation, raw=raw)

    async def send_turn(
        self, headers: dict[str, str], message: str, thread_id: object = None
    ) -> SentTurn:
        """Post one turn and return its events; whether it must have completed is the caller's."""
        body = {"message": message, "turn_id": str(uuid4())}
        if thread_id:
            body["thread_id"] = str(thread_id)
        if self._mode_override:
            body["mode_override"] = self._mode_override
        try:
            response = await self._client.post("/api/v2/chat/turns", json=body, headers=headers)
            response.raise_for_status()
            events = parse_sse(response.text)
        except (httpx.HTTPError, ValueError) as error:
            raise TargetError(f"turn: {type(error).__name__}") from error
        self._require_requested_mode(events)
        return SentTurn(body["turn_id"], events)

    async def request(
        self, method: str, path: str, headers: dict[str, str], body: dict[str, object] | None = None
    ) -> httpx.Response:
        try:
            response = await self._client.request(method, path, headers=headers, json=body)
            response.raise_for_status()
        except httpx.HTTPError as error:
            raise TargetError(f"{method} {path}: {type(error).__name__}") from error
        return response

    def _require_requested_mode(self, events: list[tuple[str, dict[str, object]]]) -> None:
        """A silent downgrade would score Advanced answers as if Agentic had run."""
        started = next((d for e, d in events if e == "turn.started"), None)
        if not self._mode_override:
            return
        if started is None:
            raise TargetError(f"mode {self._mode_override} not confirmed (no turn.started)")
        if started.get("mode_effective") != self._mode_override:
            reason = started.get("downgrade_reason")
            raise TargetError(f"mode {self._mode_override} not applied ({reason})")

    @staticmethod
    def observe(events: list[tuple[str, dict[str, object]]], latency_ms: float) -> Observation:
        final = next((d for e, d in events if e == "turn.completed"), None)
        if final is None:
            raise TargetError("turn did not complete")
        evidence = [str(d["evidence_id"]) for e, d in events if e == "evidence.added"]
        citations = final.get("citations")
        steps = tuple((str(d["tool"]), str(d["status"])) for e, d in events if e == "agent.step")
        return Observation(
            answer=str(final.get("response", "")),
            evidence_pages=pages_from_v2_events(evidence),
            abstained=final.get("status") in _ABSTAINED_STATUSES,
            latency_ms=latency_ms,
            steps=steps,
            interrupted=final.get("status") == STATUS_INTERRUPTED,
            raw={"citations": citations, "status": final.get("status")},
        )

    async def anonymous_token(self, rate_limit_retries: int = SESSION_RATE_LIMIT_RETRIES) -> str:
        """Open a guest session, waiting out up to `rate_limit_retries` 429 answers."""
        try:
            response = await self._client.post("/api/v1/auth/anonymous-session")
            for _ in range(rate_limit_retries):
                if response.status_code != httpx.codes.TOO_MANY_REQUESTS:
                    break
                await asyncio.sleep(_retry_after_seconds(response))
                response = await self._client.post("/api/v1/auth/anonymous-session")
            response.raise_for_status()
        except httpx.HTTPError as error:
            raise TargetError(f"session: {type(error).__name__}") from error
        return str(response.json()["access_token"])


def _retry_after_seconds(response: httpx.Response) -> float:
    """The server's Retry-After in seconds, or a fixed wait when it is missing or not a number."""
    value = response.headers.get("retry-after", "")
    return float(value) if value.isdigit() else SESSION_RETRY_FALLBACK_SECONDS
