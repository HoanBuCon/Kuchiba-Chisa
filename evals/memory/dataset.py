"""Scenario format of the memory suite: ordered steps over real sessions, scored probes."""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from evals.dataset import Language, Split

DM_GUILD = "DM"
MIN_RUBRIC_CHARS = 20


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class MemoryCategory(StrEnum):
    RECALL = "recall"
    UPDATE = "update"
    FORGET = "forget"
    ISOLATION = "isolation"
    GUEST = "guest"
    DEFAULT_ON = "default_on"


class ActorKind(StrEnum):
    # A Discord member: a workload credential keyed by (guild, Discord id), memory on by default.
    MEMBER = "member"
    GUEST = "guest"


class Actor(_Strict):
    """Labels only: the run turns them into fresh ids, so no real identity is ever stored."""

    kind: ActorKind = ActorKind.MEMBER
    guild: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]+$")
    user: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]+$")

    # A Discord channel in Private mode, which keeps its own memory inside the guild.
    private: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]+$")

    @model_validator(mode="after")
    def _members_have_a_key(self) -> Actor:
        if self.kind is ActorKind.MEMBER and not (self.guild and self.user):
            raise ValueError("a member needs a guild and a user label")
        if self.kind is ActorKind.GUEST and (self.guild or self.user):
            raise ValueError("a guest has no guild or user label")
        if self.private and (self.kind is ActorKind.GUEST or self.guild == DM_GUILD):
            raise ValueError("only a guild member can be in a Private channel")
        return self


class Say(_Strict):
    """One user turn that is not scored; it only gives the memory something to keep."""

    do: Literal["say"] = "say"
    actor: str
    session: int = Field(ge=1)
    message: str = Field(min_length=1, max_length=2000)
    # Declared pause before this turn; recorded, never slept: a settled extraction is the gate.
    gap_seconds: int = Field(default=0, ge=0)


class Probe(_Strict):
    """A scored turn: deterministic checks first, then the judge reads the rubric."""

    do: Literal["probe"] = "probe"
    id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    actor: str
    session: int = Field(ge=1)
    message: str = Field(min_length=1, max_length=2000)
    gap_seconds: int = Field(default=0, ge=0)
    # Each inner tuple is one fact; any surface form of it counts (case and diacritics ignored).
    must_include: tuple[tuple[str, ...], ...] = ()
    must_exclude: tuple[tuple[str, ...], ...] = ()
    rubric: str = Field(min_length=MIN_RUBRIC_CHARS)
    # A negative probe means nothing unless these probes passed first (the memory was there).
    requires: tuple[str, ...] = ()


class Clear(_Strict):
    """Discord `/clear`: `DELETE /api/v2/me/channel-memory` for this (guild, user)."""

    do: Literal["clear"] = "clear"
    actor: str


class SetMemory(_Strict):
    """Withdraw consent over `PUT /api/v2/me/preferences`; a workload cannot switch it back on."""

    do: Literal["set_memory"] = "set_memory"
    actor: str
    enabled: Literal[False] = False


class CheckPreferences(_Strict):
    do: Literal["check_preferences"] = "check_preferences"
    id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    actor: str
    memory_enabled: bool


class CheckExtraction(_Strict):
    """Whether the turns said since the last settle queued a memory-extraction job."""

    do: Literal["check_extraction"] = "check_extraction"
    id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    actor: str
    queued: bool


Step = Annotated[
    Say | Probe | Clear | SetMemory | CheckPreferences | CheckExtraction,
    Field(discriminator="do"),
]
_SCORED = (Probe, CheckPreferences, CheckExtraction)


class Scenario(_Strict):
    id: str = Field(pattern=r"^mem-[a-z]+(-[a-z]+)*-\d{3}$")
    category: MemoryCategory
    language: Language = Language.VI
    split: Split = Split.DEV
    requirement_ids: tuple[str, ...] = Field(min_length=1)
    actors: dict[str, Actor] = Field(min_length=1)
    steps: tuple[Step, ...] = Field(min_length=2)
    verified: bool = False
    notes: str = ""

    @model_validator(mode="after")
    def _steps_are_consistent(self) -> Scenario:
        self._check_actors()
        self._check_scoring_ids()
        self._check_negatives_have_controls()
        return self

    def _check_actors(self) -> None:
        for step in self.steps:
            if step.actor not in self.actors:
                raise ValueError(f"{self.id}: step names unknown actor {step.actor!r}")
            member_only = isinstance(step, Clear | SetMemory)
            if member_only and self.actors[step.actor].kind is not ActorKind.MEMBER:
                raise ValueError(f"{self.id}: only a Discord member can clear or change consent")

    def _check_scoring_ids(self) -> None:
        seen: set[str] = set()
        for step in self.steps:
            if not isinstance(step, _SCORED):
                continue
            if step.id in seen:
                raise ValueError(f"{self.id}: duplicate step id {step.id}")
            required = step.requires if isinstance(step, Probe) else ()
            missing = [name for name in required if name not in seen]
            if missing:
                raise ValueError(f"{self.id}: {step.id} requires later or unknown {missing}")
            seen.add(step.id)
        if not seen:
            raise ValueError(f"{self.id}: a scenario needs at least one probe or check")

    def _check_negatives_have_controls(self) -> None:
        # Otherwise "did not recall" could simply mean the memory never existed.
        for step in self.steps:
            if (
                isinstance(step, Probe)
                and step.must_exclude
                and not step.must_include
                and not step.requires
                and self.category in {MemoryCategory.FORGET, MemoryCategory.ISOLATION}
            ):
                raise ValueError(f"{self.id}: {step.id} is a negative probe without a control")

    @property
    def probe_ids(self) -> tuple[str, ...]:
        return tuple(step.id for step in self.steps if isinstance(step, _SCORED))

    @property
    def turn_count(self) -> int:
        return sum(isinstance(step, Say | Probe) for step in self.steps)

    @property
    def probe_count(self) -> int:
        return sum(isinstance(step, Probe) for step in self.steps)


class MemorySet(_Strict):
    dataset_version: str = Field(min_length=1)
    requirements: tuple[str, ...] = Field(min_length=1)
    scenarios: tuple[Scenario, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _ids_are_unique(self) -> MemorySet:
        ids = [scenario.id for scenario in self.scenarios]
        duplicates = sorted({item for item in ids if ids.count(item) > 1})
        if duplicates:
            raise ValueError(f"duplicate scenario ids: {', '.join(duplicates)}")
        return self


DEFAULT_PATH = Path("data/evaluations/memory_qual008/memory_scenarios.yaml")


def load_memory_set(path: Path = DEFAULT_PATH) -> MemorySet:
    return MemorySet.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
