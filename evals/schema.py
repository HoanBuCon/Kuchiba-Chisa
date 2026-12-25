"""Base model of the eval dataset files."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class StrictModel(BaseModel):
    """A misspelled key in a dataset file fails the load instead of being ignored."""

    model_config = ConfigDict(extra="forbid", frozen=True)
