"""R6-05a: the v2 chat flag defaults to on and one env var rolls it back to v1 (CH-001, REL-001)."""

from app.config.settings import Settings


def test_chat_v2_is_on_by_default(monkeypatch) -> None:
    monkeypatch.delenv("CHAT_V2_ENABLED", raising=False)

    assert Settings(_env_file=None).CHAT_V2_ENABLED is True


def test_chat_v2_env_var_false_rolls_back_to_v1(monkeypatch) -> None:
    monkeypatch.setenv("CHAT_V2_ENABLED", "false")

    assert Settings(_env_file=None).CHAT_V2_ENABLED is False
