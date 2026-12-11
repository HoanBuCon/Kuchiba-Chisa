"""The E9 query set: names written as Han-Viet readings, with canonical-name controls."""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from evals.dataset import Split

DEFAULT_PATH = Path("data/evaluations/entity_link_e9/entity_link_e9.yaml")
NAME_SLOT = "{name}"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class QueryKind(StrEnum):
    # The question names the entity by a Han-Viet reading of its Chinese name.
    VARIANT = "variant"
    # The same question frame with the entity's own title: it must link with the flag on or off.
    CANONICAL = "canonical"


class Style(StrEnum):
    ACCENTED = "accented"
    # How people type on a phone: folded, no diacritics.
    PLAIN = "plain"
    CANONICAL = "canonical"


class EntityQuery(_Strict):
    id: str = Field(pattern=r"^e9-(variant|canonical)-\d{3}$")
    kind: QueryKind
    style: Style
    query: str = Field(min_length=1)
    # Root title of the entity the question is about.
    entity: str = Field(min_length=1)
    surface: str = Field(min_length=1)
    split: Split = Split.DEV
    # Where the reading came from: the Chinese name the store holds for the entity.
    source_language: str = ""
    source_name: str = ""
    verified: bool = False

    @model_validator(mode="after")
    def _variants_have_provenance(self) -> EntityQuery:
        if self.kind is QueryKind.VARIANT and not (self.source_language and self.source_name):
            raise ValueError(f"{self.id}: a variant must record the Chinese name it came from")
        if (self.kind is QueryKind.CANONICAL) != (self.style is Style.CANONICAL):
            raise ValueError(f"{self.id}: only canonical queries use the canonical style")
        return self


class QuerySet(_Strict):
    dataset_version: str = Field(min_length=1)
    corpus_version: str = Field(min_length=1)
    generated_by: str = Field(min_length=1)
    frames: tuple[str, ...] = Field(min_length=1)
    queries: tuple[EntityQuery, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _consistent(self) -> QuerySet:
        for frame in self.frames:
            if frame.count(NAME_SLOT) != 1:
                raise ValueError(f"frame needs exactly one {NAME_SLOT}: {frame!r}")
        ids = [query.id for query in self.queries]
        if len(set(ids)) != len(ids):
            raise ValueError("duplicate query ids")
        return self


def load_query_set(path: Path = DEFAULT_PATH) -> QuerySet:
    return QuerySet.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
