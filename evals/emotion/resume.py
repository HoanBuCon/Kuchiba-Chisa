"""Reuse of settled results from an earlier run, guarded by prompt hashes (RESONA v2 §5.4)."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Collection, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from unittest import mock

from app.domain.services.state_manager import StateManager

HASH_LENGTH = 12
TRUST_ALL = "all"
# Deterministic for an unchanged prompt, so calling again would only repeat the failure.
FINAL_ERRORS = frozenset({"TOKEN_OVERFLOW"})
_PINNED_CIRCADIAN = ("pinned", "pinned")


class ResumeError(ValueError):
    """The earlier run file cannot be resumed from."""


def short_hash(*parts: str) -> str:
    digest = hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()
    return digest[:HASH_LENGTH]


@contextmanager
def pinned_circadian() -> Iterator[None]:
    """The prompt names the hour of day; a hash must not change with the clock."""
    with mock.patch.object(StateManager, "get_circadian_context", return_value=_PINNED_CIRCADIAN):
        yield


def schema_json(schema: dict[str, Any]) -> str:
    return json.dumps(schema, sort_keys=True, ensure_ascii=False)


def is_settled(error: str | None) -> bool:
    """A succeeded call, or one that fails identically every time."""
    return error is None or error in FINAL_ERRORS


def parse_trusted(text: str | None) -> frozenset[str]:
    if not text:
        return frozenset()
    return frozenset(part.strip() for part in text.split(",") if part.strip())


@dataclass(frozen=True)
class Unit:
    """One earlier result and what decides whether it may be reused."""

    key: Any
    group: str
    settled: bool
    previous_hash: str | None
    current_hash: str


@dataclass
class GroupTally:
    reused: int = 0
    errored: int = 0
    hash_mismatch: int = 0
    unhashed: int = 0


@dataclass
class ResumePlan:
    reusable: set[Any] = field(default_factory=set)
    tallies: dict[str, GroupTally] = field(default_factory=dict)

    def lines(self, to_run: Counter[str]) -> list[str]:
        """Per group: reused against re-run, and why a result was not reused."""
        rows = []
        for group in sorted(self.tallies.keys() | to_run.keys()):
            tally = self.tallies.get(group, GroupTally())
            rows.append(
                f"    {group}: reused {tally.reused}, to run {to_run.get(group, 0)}"
                f" (errored {tally.errored}, prompt changed {tally.hash_mismatch},"
                f" unhashed and not trusted {tally.unhashed})"
            )
        return rows


def plan_resume(units: Iterable[Unit], trusted: Collection[str] = ()) -> ResumePlan:
    """Reusable keys: settled, and written by the same prompt (or an explicitly trusted group)."""
    plan = ResumePlan()
    trusted_all = TRUST_ALL in trusted
    for unit in units:
        tally = plan.tallies.setdefault(unit.group, GroupTally())
        if not unit.settled:
            tally.errored += 1
        elif unit.previous_hash is None and not (trusted_all or unit.group in trusted):
            tally.unhashed += 1
        elif unit.previous_hash not in (None, unit.current_hash):
            tally.hash_mismatch += 1
        else:
            tally.reused += 1
            plan.reusable.add(unit.key)
    return plan


def load_previous(path: Path, kind: str, *, dry_run: bool) -> dict[str, Any]:
    """The earlier run document; a dry-run file never feeds a real run."""
    previous: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    if previous.get("kind") != kind:
        raise ResumeError(f"{path} is a {previous.get('kind')!r} run, expected {kind!r}")
    if previous.get("meta", {}).get("dry_run") and not dry_run:
        raise ResumeError(f"{path} comes from a dry run; its replies are fake")
    return previous


def carried_spend(previous: dict[str, Any] | None) -> float:
    """Everything earlier invocations spent, kept apart from this run's own spend."""
    if previous is None:
        return 0.0
    meta = previous.get("meta", {})
    return float(meta.get("spend_usd", 0.0)) + float(meta.get("previous_spend_usd", 0.0))
