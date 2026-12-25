"""Every dataset file of the eval suites rejects unknown keys and stays immutable."""

from __future__ import annotations

import pytest
from pydantic import BaseModel, ValidationError

from evals.dataset import PageRef
from evals.entity_link.dataset import EntityQuery, QuerySet
from evals.memory.dataset import Actor, MemorySet
from evals.schema import StrictModel


@pytest.mark.parametrize("model", [PageRef, Actor, MemorySet, EntityQuery, QuerySet])
def test_dataset_models_share_the_strict_base(model: type[BaseModel]) -> None:
    assert issubclass(model, StrictModel)


def test_an_unknown_key_is_rejected() -> None:
    with pytest.raises(ValidationError, match="extra_forbidden"):
        PageRef.model_validate({"title": "Trang", "pageid": 1, "pagid": 2})


def test_a_loaded_row_cannot_be_changed() -> None:
    page = PageRef(title="Trang", pageid=1)

    with pytest.raises(ValidationError, match="frozen_instance"):
        page.pageid = 2
