"""R6-05a: the v2 chat flag defaults to on and one env var rolls it back to v1 (CH-001, REL-001)."""

from app.config.settings import Settings


def test_chat_v2_is_on_by_default(monkeypatch) -> None:
    monkeypatch.delenv("CHAT_V2_ENABLED", raising=False)

    assert Settings(_env_file=None).CHAT_V2_ENABLED is True


def test_chat_v2_env_var_false_rolls_back_to_v1(monkeypatch) -> None:
    monkeypatch.setenv("CHAT_V2_ENABLED", "false")

    assert Settings(_env_file=None).CHAT_V2_ENABLED is False


def test_startup_reports_v2_without_a_corpus_release() -> None:
    from app.main import chat_v2_configuration_errors

    def config(enabled: bool, version: str) -> Settings:
        return Settings(_env_file=None, CHAT_V2_ENABLED=enabled, KNOWLEDGE_CORPUS_VERSION=version)

    missing = config(True, " ")
    rolled_back = config(False, "")
    configured = config(True, "2026.12.04-1")

    assert chat_v2_configuration_errors(missing) == [
        "CHAT_V2_ENABLED requires KNOWLEDGE_CORPUS_VERSION"
    ]
    assert chat_v2_configuration_errors(rolled_back) == []
    assert chat_v2_configuration_errors(configured) == []
