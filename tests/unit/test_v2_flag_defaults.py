"""ADR-0010 / R6-05a: v2 flags default on and the v1 chat routes default unmounted."""

from __future__ import annotations

import pytest

from app import main
from app.config.settings import Settings

V2_FLAGS_ON_BY_DEFAULT = (
    "CHAT_V2_ENABLED",
    "RESONA_V3_DECAY_ON_READ",
    "RESONA_V3_RELATIONSHIP",
    "RESONA_V3_MOOD",
    "RESONA_V3_APPRAISAL",
    "RESONA_V3_SEPARATE_LABELLER",
    "RESONA_V3_AMBIENT_BLEND",
    "ADV_SUBQUERIES",
    "ADV_CONTEXT_PACKER",
    "ADV_PARENT_EXPANSION",
    "ADV_CORRECTIVE",
    "ADV_WEB",
    "ENTITY_LINK_HAN_VIET",
    "MEMORY_REFLECTION_ENABLED",
)


@pytest.mark.parametrize("flag", V2_FLAGS_ON_BY_DEFAULT)
def test_v2_flag_defaults_on(flag: str) -> None:
    assert Settings.model_fields[flag].default is True


def test_paid_search_stays_opt_in_so_adv_web_is_inert_without_a_key() -> None:
    assert Settings.model_fields["ENABLE_PAID_SEARCH"].default is False


def test_v1_chat_routes_are_not_mounted_by_default() -> None:
    assert main.V1_CHAT_ROUTES_MOUNTED is False
    paths = set(main.create_app().openapi()["paths"])
    assert not any(path.startswith(("/api/v1/chat", "/api/v1/community")) for path in paths)
    assert "/api/v2/chat/turns" in paths
