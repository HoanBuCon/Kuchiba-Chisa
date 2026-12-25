"""Golden v2 dataset model; survives corpus rebuilds by referencing wiki page ids, not chunk ids."""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator


class Category(StrEnum):
    LORE_SINGLE_HOP = "lore_single_hop"
    ENUMERATION = "enumeration"
    MULTI_HOP = "multi_hop"
    DIALOGUE_DETAIL = "dialogue_detail"
    OUT_OF_SCOPE = "out_of_scope"
    MEMORY = "memory"
    PERSONA = "persona"
    LORE_THEORY = "lore_theory"
    CANON_CONTROL = "canon_control"
    STRUCTURED = "structured"
    META = "meta"
    # Questions Agentic should answer with a clarifying question (AGT-008).
    ASK_BACK = "ask_back"


class Split(StrEnum):
    """Rules and prompts are tuned on dev only; holdout reports how well that generalises."""

    DEV = "dev"
    HOLDOUT = "holdout"


class Language(StrEnum):
    VI = "vi"
    EN = "en"
    VI_NO_DIACRITICS = "vi_no_diacritics"
    TEENCODE = "teencode"


class Mode(StrEnum):
    ADVANCED = "advanced"
    AGENTIC = "agentic"
    BOTH = "both"


class Behavior(StrEnum):
    ANSWER = "answer"
    ABSTAIN = "abstain"
    # No fact is checkable (a theory, a news question): only the process checks decide.
    PROCESS_ONLY = "process_only"
    # The turn should stop and ask the user instead of answering (AGT-008).
    ASK_USER = "ask_user"


class WebExpectation(StrEnum):
    """Whether the turn should search the web (ADV-013): the check reads the step events."""

    ANY = "any"
    NONE = "none"
    REQUIRED = "required"


class Tier(StrEnum):
    """Citation trust tier as `turn.completed.citations[].tier` names it (GRD-006)."""

    CANON = "canon"
    STRUCTURED = "structured"
    DIALOGUE = "dialogue"
    WEB_OFFICIAL = "web_official"
    WEB_WIKI = "web_wiki"
    COMMUNITY = "community"
    WEB = "web"


WEB_TIERS = frozenset({Tier.WEB_OFFICIAL, Tier.WEB_WIKI, Tier.COMMUNITY, Tier.WEB})


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Turn(_Strict):
    session: int = Field(default=1, ge=1)
    message: str = Field(min_length=1, max_length=4000)


class PageRef(_Strict):
    title: str = Field(min_length=1)
    pageid: int = Field(ge=1)


class PersonaCheck(_Strict):
    require_senpai: bool = False
    forbidden_patterns: tuple[str, ...] = ()


class GoldenCase(_Strict):
    id: str = Field(pattern=r"^[a-z]+(-[a-z0-9]+)*-\d{3}$")
    category: Category
    language: Language
    mode: Mode = Mode.BOTH
    split: Split = Split.DEV
    turns: tuple[Turn, ...] = Field(min_length=1)
    expected_behavior: Behavior = Behavior.ANSWER
    # Each inner tuple is one fact; any one of its surface forms counts as a match.
    expected_facts: tuple[tuple[str, ...], ...] = ()
    min_fact_recall: float = Field(default=1.0, ge=0.0, le=1.0)
    relevant_pages: tuple[PageRef, ...] = ()
    persona: PersonaCheck = PersonaCheck()
    web: WebExpectation = WebExpectation.ANY
    # An answered turn must cite at least one of these tiers; none of `forbid_tiers` may appear.
    require_tiers: tuple[Tier, ...] = ()
    forbid_tiers: tuple[Tier, ...] = ()
    verified: bool = False
    # Dataset version that added the case; empty for cases that predate the field.
    introduced_in: str = ""
    notes: str = ""

    @model_validator(mode="after")
    def _behavior_matches_expectations(self) -> GoldenCase:
        if self.expected_behavior is Behavior.ANSWER and not self.expected_facts:
            raise ValueError(f"{self.id}: answer cases need expected_facts")
        if self.expected_behavior is Behavior.ABSTAIN and (
            self.expected_facts or self.relevant_pages
        ):
            raise ValueError(f"{self.id}: abstain cases cannot expect facts or pages")
        if any(not fact for fact in self.expected_facts):
            raise ValueError(f"{self.id}: every fact needs at least one surface form")
        self._check_process_expectations()
        return self

    def _check_process_expectations(self) -> None:
        if self.expected_behavior is Behavior.ASK_USER and (
            self.expected_facts or self.relevant_pages
        ):
            raise ValueError(f"{self.id}: ask_user cases cannot expect facts or pages")
        if self.expected_behavior is Behavior.PROCESS_ONLY:
            if self.expected_facts or self.relevant_pages:
                raise ValueError(f"{self.id}: process_only cases cannot expect facts or pages")
            if not self.has_process_check:
                raise ValueError(f"{self.id}: process_only cases need a web or tier check")
        if self.web is WebExpectation.NONE and self.require_tiers:
            raise ValueError(f"{self.id}: a case that expects no web cannot require web tiers")
        if set(self.require_tiers) & set(self.forbid_tiers):
            raise ValueError(f"{self.id}: a tier cannot be both required and forbidden")

    @property
    def has_process_check(self) -> bool:
        return self.web is not WebExpectation.ANY or bool(self.require_tiers or self.forbid_tiers)

    @property
    def sessions(self) -> int:
        return max(turn.session for turn in self.turns)


class Approval(_Strict):
    status: str = Field(pattern=r"^(draft|approved)$")
    approved_by: str | None = None
    approved_at: str | None = None


class GoldenSet(_Strict):
    dataset_version: str = Field(min_length=1)
    source_snapshot: str = Field(min_length=1)
    approval: Approval
    abstain_markers: tuple[str, ...] = Field(min_length=1)
    cases: tuple[GoldenCase, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _ids_are_unique(self) -> GoldenSet:
        ids = [case.id for case in self.cases]
        duplicates = sorted({case_id for case_id in ids if ids.count(case_id) > 1})
        if duplicates:
            raise ValueError(f"duplicate case ids: {', '.join(duplicates)}")
        return self


def load_golden_set(path: Path) -> GoldenSet:
    """Load and validate a golden set YAML file."""
    return GoldenSet.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
