"""What the core memory jobs share to show a profile and read the model's proposal (MEM-006)."""

from __future__ import annotations

from collections.abc import Collection, Sequence
from typing import Any


def split_by_author(
    items: Sequence[str], job_owned: Collection[str]
) -> tuple[list[str], list[str]]:
    """Entries written by the person, then entries a job wrote, each in profile order."""
    by_person = [item for item in items if item not in job_owned]
    by_job = [item for item in items if item in job_owned]
    return by_person, by_job


def string_items(value: Any) -> list[str]:
    """The strings of a model-written array; anything that is not a list yields nothing."""
    return [item for item in value if isinstance(item, str)] if isinstance(value, list) else []
