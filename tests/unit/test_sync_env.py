"""`make env`: plan first, confirm once, never edit old lines, never print values (STD-SEC-002)."""

from __future__ import annotations

import ast
import re
import shutil
import subprocess
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from scripts import sync_env

REPO_ROOT = Path(__file__).resolve().parents[2]

EXAMPLE = """# Sample config
# Environment: dev | prod
APP_ENV=dev
# API port
APP_PORT=18000
# Must be filled
DB_PASSWORD=change_me
API_TOKEN=
SECRET_KEY=change_this_to_a_strong_random_secret
# Optional
# OPTIONAL_FLAG=true
"""
SETTINGS = """
class Settings(BaseSettings):
    APP_ENV: str = "dev"
    APP_PORT: int = 1
    SECRET_KEY: str = Field(min_length=32)
    ADV_SUBQUERIES: bool = False
    KNOWLEDGE_CORPUS_VERSION: str = ""
"""
SENTINEL = "sentinel-value-9f3a"


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        stream.write(text)


def read(path: Path) -> str:
    with path.open(encoding="utf-8", newline="") as stream:
        return stream.read()


def backups(root: Path, name: str = ".env") -> list[Path]:
    return sorted(root.glob(f"{name}.bak-*"))


@pytest.fixture
def root(tmp_path: Path) -> Path:
    write(tmp_path / ".env.example", EXAMPLE)
    write(tmp_path / "app/config/settings.py", SETTINGS)
    return tmp_path


@pytest.fixture
def no_input(monkeypatch):
    """Simulate a missing keyboard: input() hits EOF."""

    def eof(_prompt=""):
        raise EOFError

    monkeypatch.setattr("builtins.input", eof)


def answers(monkeypatch, *replies: str) -> list[str]:
    asked: list[str] = []
    queue = iter(replies)

    def fake(prompt=""):
        asked.append(prompt)
        return next(queue)

    monkeypatch.setattr("builtins.input", fake)
    return asked


def run(root: Path, *args: str) -> int:
    return sync_env.main(["--root", str(root), "--only", "root", *args])


def test_creates_env_from_example_after_confirmation(root, monkeypatch, capsys):
    answers(monkeypatch, "n", "y")  # no secrets, then apply
    assert run(root) == 0
    assert read(root / ".env") == EXAMPLE
    out = capsys.readouterr().out
    assert "DB_PASSWORD" in out and "API_TOKEN" in out  # still need a human value


def test_confirmation_defaults_to_no_and_writes_nothing(root, monkeypatch, capsys):
    answers(monkeypatch, "n", "")  # no secrets, Enter at the confirmation
    run(root)
    assert not (root / ".env").exists()
    assert "nothing was written" in capsys.readouterr().out


def test_yes_skips_the_question(root, monkeypatch):
    answers(monkeypatch)  # any input() call would raise StopIteration
    run(root, "--yes")
    assert read(root / ".env") == EXAMPLE


def test_non_interactive_without_yes_writes_nothing_and_says_how_to_rerun(root, no_input, capsys):
    run(root)
    assert not (root / ".env").exists()
    assert "--yes" in capsys.readouterr().out


def test_dry_run_writes_nothing_and_asks_nothing(root, monkeypatch, capsys):
    write(root / ".env", f"APP_ENV=dev\nOLD_KEY={SENTINEL}\n")
    answers(monkeypatch)  # asking would raise
    run(root, "--dry-run")
    assert read(root / ".env") == f"APP_ENV=dev\nOLD_KEY={SENTINEL}\n"
    assert not backups(root)
    assert SENTINEL not in capsys.readouterr().out


def test_appends_only_missing_keys_with_comments_and_keeps_old_lines(root, monkeypatch, capsys):
    original = f"# mine\nAPP_ENV=prod\nDB_PASSWORD={SENTINEL}\n\nAPP_PORT=19999\n"
    write(root / ".env", original)
    run(root, "--yes")
    result = read(root / ".env")
    assert result.startswith(original)
    appended = result[len(original) :]
    assert "# Must be filled" not in appended  # DB_PASSWORD already existed
    assert "API_TOKEN=" in appended and "SECRET_KEY=" in appended
    assert "APP_ENV=dev" not in result and result.count("APP_PORT=") == 1
    assert SENTINEL not in capsys.readouterr().out


def test_appended_keys_carry_their_example_comment(root):
    write(root / ".env", "APP_ENV=dev\nDB_PASSWORD=x\nAPI_TOKEN=\nSECRET_KEY=y\n")
    run(root, "--yes")
    assert "# API port\nAPP_PORT=18000" in read(root / ".env")


def test_second_run_changes_nothing(root):
    write(root / ".env", "APP_ENV=dev\n")
    run(root, "--yes")
    first = read(root / ".env")
    run(root, "--yes")
    assert read(root / ".env") == first


def test_commented_optional_keys_are_neither_added_nor_extra(root, capsys):
    write(root / ".env", EXAMPLE.replace("# OPTIONAL_FLAG=true", "OPTIONAL_FLAG=false"))
    run(root, "--yes", "--remove-extra")
    assert "OPTIONAL_FLAG=false" in read(root / ".env")
    write(root / ".env", "APP_ENV=dev\n")
    run(root, "--yes")
    assert "OPTIONAL_FLAG" not in read(root / ".env")


def test_extras_are_classified_known_versus_obsolete(root, capsys):
    write(
        root / ".env",
        EXAMPLE
        + f"ADV_SUBQUERIES=true\nKNOWLEDGE_CORPUS_VERSION=1\nCELERY_BROKER_URL={SENTINEL}\n",
    )
    run(root, "--dry-run")
    out = capsys.readouterr().out
    known_part, _, obsolete_part = out.partition("extra keys")
    assert "ADV_SUBQUERIES" in known_part and "KNOWLEDGE_CORPUS_VERSION" in known_part
    assert "CELERY_BROKER_URL" in obsolete_part and "ADV_SUBQUERIES" not in obsolete_part
    assert SENTINEL not in out


def test_known_settings_are_never_removed_even_with_remove_extra(root):
    write(root / ".env", EXAMPLE + "ADV_SUBQUERIES=true\nCELERY_BROKER_URL=x\n")
    run(root, "--yes", "--remove-extra")
    result = read(root / ".env")
    assert "ADV_SUBQUERIES=true" in result and "CELERY_BROKER_URL" not in result
    assert read(backups(root)[-1]).endswith("CELERY_BROKER_URL=x\n")


def test_compose_variables_count_as_known(root):
    write(root / "docker-compose.yml", "services:\n  a:\n    image: ${REGISTRY_IMAGE:-x}\n")
    write(root / ".env", EXAMPLE + "REGISTRY_IMAGE=1\n")
    run(root, "--yes", "--remove-extra")
    assert "REGISTRY_IMAGE=1" in read(root / ".env")


@pytest.mark.parametrize(
    ("replies", "kept", "removed"),
    [
        (["y", "n", "y"], {"B_KEY"}, {"A_KEY"}),
        (["", "", "y"], {"A_KEY", "B_KEY"}, set()),
        (["a", "y"], set(), {"A_KEY", "B_KEY"}),
        (["k", "y"], {"A_KEY", "B_KEY"}, set()),
        (["n", "a", "y"], {"A_KEY"}, {"B_KEY"}),
    ],
)
def test_per_key_removal_answers(root, monkeypatch, replies, kept, removed):
    write(root / ".env", EXAMPLE + "A_KEY=1\nB_KEY=2\n")
    answers(monkeypatch, *replies)
    run(root)
    result = read(root / ".env")
    assert all(f"{key}=" in result for key in kept)
    assert all(f"{key}=" not in result for key in removed)
    assert bool(backups(root)) is bool(removed)


def test_removal_question_at_eof_keeps_everything(root, no_input):
    write(root / ".env", EXAMPLE + "A_KEY=1\n")
    run(root)
    assert "A_KEY=1" in read(root / ".env")


def test_keep_extra_never_asks_about_keys(root, monkeypatch):
    write(root / ".env", "APP_ENV=dev\nA_KEY=1\n")
    asked = answers(monkeypatch, "n", "y")
    run(root, "--keep-extra")
    assert not any("Remove" in prompt for prompt in asked)
    assert "A_KEY=1" in read(root / ".env")


def test_crlf_and_missing_final_newline_are_preserved(root):
    write(root / ".env", "APP_ENV=dev\r\nAPP_PORT=1")
    run(root, "--yes")
    result = read(root / ".env")
    assert result.startswith("APP_ENV=dev\r\nAPP_PORT=1\r\n")
    assert "\n" not in result.replace("\r\n", "")


def test_bom_and_spaces_around_equals_are_understood(root):
    write(root / ".env", "\ufeffAPP_ENV = prod\n")
    run(root, "--yes")
    assert read(root / ".env").count("APP_ENV") == 1
    assert read(root / ".env").startswith("\ufeff")


def test_duplicates_are_warned_and_never_fixed(root, capsys):
    text = EXAMPLE + f"APP_PORT={SENTINEL}\n"
    write(root / ".env", text)
    run(root, "--yes")
    out = capsys.readouterr().out
    assert "more than once" in out and "APP_PORT" in out and SENTINEL not in out
    assert read(root / ".env") == text


def test_generate_secrets_fills_only_local_secrets_and_never_prints_values(root, capsys):
    run(root, "--yes", "--generate-secrets")
    result = read(root / ".env")
    secret = sync_env.read_value(result, "SECRET_KEY")
    assert secret and len(secret) >= 32 and "change_this" not in secret
    assert (
        sync_env.read_value(result, "DB_PASSWORD") == "change_me"
    )  # third-party/password: untouched
    out = capsys.readouterr().out
    assert "SECRET_KEY" in out and secret not in out


def test_yes_alone_does_not_generate_secrets(root):
    run(root, "--yes")
    assert (
        sync_env.read_value(read(root / ".env"), "SECRET_KEY")
        == "change_this_to_a_strong_random_secret"
    )


def test_generation_can_be_accepted_interactively(root, monkeypatch):
    answers(monkeypatch, "y", "y")  # generate, then apply
    run(root)
    assert "change_this" not in read(root / ".env")


def test_existing_secrets_are_never_regenerated(root):
    write(
        root / ".env",
        EXAMPLE.replace(
            "SECRET_KEY=change_this_to_a_strong_random_secret", f"SECRET_KEY={SENTINEL}"
        ),
    )
    run(root, "--yes", "--generate-secrets")
    assert sync_env.read_value(read(root / ".env"), "SECRET_KEY") == SENTINEL


def test_paired_workload_secret_gets_one_value_in_both_files(tmp_path, capsys):
    write(
        tmp_path / ".env.example",
        "DISCORD_WORKLOAD_JWT_SECRET=replace_with_a_secret\nCORE_RAG_WORKLOAD_JWT_SECRET=replace_with_x\n",
    )
    write(tmp_path / "discord/.env.example", "CORE_RAG_WORKLOAD_JWT_SECRET=replace_with_the_same\n")
    sync_env.main(["--root", str(tmp_path), "--yes", "--generate-secrets"])
    core = read(tmp_path / ".env")
    bot = read(tmp_path / "discord/.env")
    values = {
        sync_env.read_value(core, "DISCORD_WORKLOAD_JWT_SECRET"),
        sync_env.read_value(core, "CORE_RAG_WORKLOAD_JWT_SECRET"),
        sync_env.read_value(bot, "CORE_RAG_WORKLOAD_JWT_SECRET"),
    }
    assert len(values) == 1 and len(next(iter(values))) >= 32
    out = capsys.readouterr().out
    assert next(iter(values)) not in out and "same value written for" in out


def test_new_bot_file_copies_the_core_value_that_already_exists(tmp_path):
    write(tmp_path / ".env.example", "DISCORD_WORKLOAD_JWT_SECRET=replace_with_a\n")
    write(tmp_path / ".env", f"DISCORD_WORKLOAD_JWT_SECRET={SENTINEL}\n")
    write(tmp_path / "discord/.env.example", "CORE_RAG_WORKLOAD_JWT_SECRET=replace_with_x\n")
    sync_env.main(["--root", str(tmp_path), "--only", "discord", "--yes", "--generate-secrets"])
    assert (
        sync_env.read_value(read(tmp_path / "discord/.env"), "CORE_RAG_WORKLOAD_JWT_SECRET")
        == SENTINEL
    )


def test_all_three_pairs_are_handled_and_missing_examples_skipped(tmp_path, capsys):
    write(tmp_path / ".env.example", "A=1\n")
    write(tmp_path / "frontend/.env.example", "VITE_X=1\n")
    sync_env.main(["--root", str(tmp_path), "--yes"])
    assert (tmp_path / ".env").exists() and (tmp_path / "frontend/.env").exists()
    assert not (tmp_path / "discord/.env").exists()
    assert "skipped" in capsys.readouterr().out


def test_only_limits_the_pairs(tmp_path):
    write(tmp_path / ".env.example", "A=1\n")
    write(tmp_path / "frontend/.env.example", "VITE_X=1\n")
    sync_env.main(["--root", str(tmp_path), "--only", "frontend", "--yes"])
    assert (tmp_path / "frontend/.env").exists() and not (tmp_path / ".env").exists()


def test_no_example_at_all_is_an_error(tmp_path):
    assert sync_env.main(["--root", str(tmp_path)]) == 1


def test_values_never_appear_in_any_output(root, monkeypatch, capsys):
    write(
        root / ".env",
        f"APP_ENV={SENTINEL}\nOLD_KEY={SENTINEL}\nAPP_PORT={SENTINEL}\nAPP_PORT={SENTINEL}\n",
    )
    answers(monkeypatch, "n", "n", "y")  # keep OLD_KEY, no secrets, apply
    run(root)
    captured = capsys.readouterr()
    assert SENTINEL not in captured.out + captured.err


def test_append_block_is_dated():
    example = sync_env.parse_example(EXAMPLE)
    text = sync_env.append_missing("A=1", example, ["APP_PORT"], date(2026, 12, 8))
    assert text == "A=1\n\n# Added by `make env` on 2026-12-08\n# API port\nAPP_PORT=18000\n"


def test_section_banners_are_not_copied_as_key_comments():
    example = sync_env.parse_example("# ── Redis ──\nREDIS_URL=x\n# why\nOTHER=1\n")
    assert example.comments["REDIS_URL"] == [] and example.comments["OTHER"] == ["# why"]


# ---- the real repository files ------------------------------------------------------


def _settings_class_fields() -> dict[str, ast.AnnAssign]:
    tree = ast.parse((REPO_ROOT / "app/config/settings.py").read_text(encoding="utf-8"))
    settings = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Settings")
    return {
        n.target.id: n
        for n in settings.body
        if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name)
    }


def _example_names() -> set[str]:
    text = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    return set(re.findall(r"^\s*#?\s*([A-Z][A-Z0-9_]*)=", text, re.M))


# Fields that are intentionally absent from .env.example. Empty on purpose: add a key here only with
# a reason, otherwise document it in the example.
EXAMPLE_EXEMPT_FIELDS: frozenset[str] = frozenset()


def test_every_settings_field_is_documented_in_env_example():
    missing = set(_settings_class_fields()) - _example_names() - EXAMPLE_EXEMPT_FIELDS
    assert (
        not missing
    ), f"add these Settings fields to .env.example (active or commented): {sorted(missing)}"


def test_local_secret_list_matches_the_long_random_fields_in_settings():
    long_strings = {
        name
        for name, node in _settings_class_fields().items()
        if isinstance(node.annotation, ast.Name)
        and node.annotation.id == "str"
        and node.value is not None
        and "min_length=32" in ast.unparse(node.value)
    }
    assert long_strings == {"SECRET_KEY", "JWT_SECRET", "DISCORD_WORKLOAD_JWT_SECRET"}
    assert long_strings <= sync_env.LOCAL_SECRET_KEYS


def _assert_secrets_are_placeholders(example):
    for key in sync_env.LOCAL_SECRET_KEYS & set(example.lines):
        assert sync_env.is_placeholder(sync_env.example_value(example, key))


def test_the_real_root_example_covers_the_secrets_the_script_can_generate():
    root_example = sync_env.parse_example((REPO_ROOT / ".env.example").read_text(encoding="utf-8"))
    assert {"SECRET_KEY", "JWT_SECRET", "DISCORD_WORKLOAD_JWT_SECRET"} <= set(root_example.lines)
    _assert_secrets_are_placeholders(root_example)


def test_the_real_bot_example_covers_the_shared_workload_secret():
    # The isolated test image ships the Core only, without the bot package.
    path = REPO_ROOT / "discord/.env.example"
    if not path.exists():
        pytest.skip("discord/ is not part of this checkout")
    bot_example = sync_env.parse_example(path.read_text(encoding="utf-8"))
    assert "CORE_RAG_WORKLOAD_JWT_SECRET" in bot_example.lines
    _assert_secrets_are_placeholders(bot_example)


def test_the_real_example_is_in_sync_with_itself(tmp_path, capsys):
    write(tmp_path / ".env.example", (REPO_ROOT / ".env.example").read_text(encoding="utf-8"))
    write(tmp_path / ".env", (REPO_ROOT / ".env.example").read_text(encoding="utf-8"))
    sync_env.main(["--root", str(tmp_path), "--only", "root", "--dry-run"])
    assert "up to date" in capsys.readouterr().out


# ---- --tidy ------------------------------------------------------------------------

TIDY_EXAMPLE = """# Top note

# -- App --
# Environment
APP_ENV=dev
APP_PORT=18000

# -- Secrets --
# Must be filled
DB_PASSWORD=change_me
# OPTIONAL_FLAG=true
LAST_KEY=1
"""


def tidy(root: Path, *args: str) -> int:
    return run(root, "--tidy", "--yes", *args)


def test_tidy_reorders_to_the_example_layout_and_keeps_values(root, capsys):
    write(root / ".env.example", TIDY_EXAMPLE)
    write(root / ".env", f"LAST_KEY=9\nDB_PASSWORD={SENTINEL}\nAPP_PORT=1\nAPP_ENV=prod\n")
    tidy(root)
    expected = TIDY_EXAMPLE.replace("APP_ENV=dev", "APP_ENV=prod").replace(
        "APP_PORT=18000", "APP_PORT=1"
    )
    expected = expected.replace("DB_PASSWORD=change_me", f"DB_PASSWORD={SENTINEL}").replace(
        "LAST_KEY=1", "LAST_KEY=9"
    )
    assert read(root / ".env") == expected.replace("\n\n\n", "\n\n")
    assert read(backups(root)[-1]).startswith("LAST_KEY=9")
    assert SENTINEL not in capsys.readouterr().out


def test_tidy_is_idempotent(root):
    write(root / ".env.example", TIDY_EXAMPLE)
    write(
        root / ".env",
        f"# my own note\nOLD={SENTINEL}\nAPP_PORT=1   \n\n\n\nDB_PASSWORD=x\nAPP_PORT=2\nKNOWN=1\n",
    )
    tidy(root)
    first = read(root / ".env")
    tidy(root)
    assert read(root / ".env") == first


def test_tidy_second_run_reports_nothing_to_write(root, capsys):
    write(root / ".env.example", TIDY_EXAMPLE)
    write(root / ".env", "APP_ENV=a\n")
    tidy(root)
    capsys.readouterr()
    tidy(root)
    out = capsys.readouterr().out
    assert "Nothing to write" in out
    assert "TIDY: rewrite" not in out
    assert "already in the layout" in out


def test_tidy_activates_an_optional_key_in_place_and_keeps_others_commented(root):
    write(root / ".env.example", TIDY_EXAMPLE)
    write(root / ".env", "OPTIONAL_FLAG=false\n")
    tidy(root)
    result = read(root / ".env")
    assert "DB_PASSWORD=change_me\nOPTIONAL_FLAG=false\nLAST_KEY=1" in result
    assert "# OPTIONAL_FLAG" not in result
    write(root / ".env", "APP_ENV=dev\n")
    tidy(root)
    assert "# OPTIONAL_FLAG=true" in read(root / ".env")


def test_tidy_fills_missing_keys_from_the_example(root):
    write(root / ".env.example", TIDY_EXAMPLE)
    write(root / ".env", "APP_PORT=5\n")
    tidy(root)
    assert "APP_ENV=dev\nAPP_PORT=5\n" in read(root / ".env")


def test_tidy_known_settings_go_to_a_titled_block_and_unknown_are_kept_by_default(root):
    write(root / ".env", "ADV_SUBQUERIES=true\nOBSOLETE_KEY=1\nAPP_ENV=dev\n")
    tidy(root)
    result = read(root / ".env")
    known, _, rest = result.partition(sync_env.TIDY_KNOWN_HEADER)
    assert "ADV_SUBQUERIES=true" in rest.partition(sync_env.TIDY_UNRECOGNISED_HEADER)[0]
    assert "OBSOLETE_KEY=1" in rest.partition(sync_env.TIDY_UNRECOGNISED_HEADER)[2]
    assert "ADV_SUBQUERIES" not in known


def test_tidy_drops_obsolete_keys_only_after_confirmation(root, monkeypatch):
    write(root / ".env", "APP_ENV=dev\nOLD_A=1\nOLD_B=2\nADV_SUBQUERIES=true\n")
    answers(monkeypatch, "y", "n", "n", "y")  # drop OLD_A, keep OLD_B, no secrets, apply
    run(root, "--tidy")
    result = read(root / ".env")
    assert "OLD_A" not in result and "OLD_B=2" in result and "ADV_SUBQUERIES=true" in result
    assert "OLD_A=1" in read(backups(root)[-1])


def test_tidy_collapses_duplicates_to_the_last_value_and_names_them(root, capsys):
    write(root / ".env", f"APP_PORT={SENTINEL}\nAPP_PORT=last\nAPP_ENV=dev\n")
    tidy(root)
    result = read(root / ".env")
    assert result.count("APP_PORT=") == 1 and "APP_PORT=last" in result
    out = capsys.readouterr().out
    assert "collapsed" in out and "APP_PORT" in out and SENTINEL not in out


def test_tidy_preserves_value_text_byte_for_byte(root):
    write(root / ".env.example", TIDY_EXAMPLE)
    lines = [
        'APP_ENV="a # not a comment"',
        "APP_PORT=8000 # inline comment",
        "export DB_PASSWORD='quo ted'",
        "LAST_KEY=a=b==",
    ]
    write(root / ".env", "\n".join(reversed(lines)) + "\n")
    tidy(root)
    result = read(root / ".env")
    assert all(line in result.split("\n") for line in lines)


def test_tidy_keeps_assignment_whitespace_and_keeps_crlf_and_bom(root):
    write(root / ".env", "\ufeffAPP_PORT=1  \t\r\nAPP_ENV=dev\r\n")
    tidy(root)
    result = read(root / ".env")
    assert result.startswith("\ufeff") and result.count("\r\n") == result.count("\n")
    assert (
        "APP_PORT=1  \t\r\n" in result
        and result.endswith("\r\n")
        and not result.endswith("\r\n\r\n")
    )


def test_tidy_keeps_the_users_own_notes_in_a_block_at_the_end(root):
    write(root / ".env", "# remember to rotate this\nAPP_ENV=dev\n")
    tidy(root)
    result = read(root / ".env")
    assert result.rstrip().endswith(f"{sync_env.TIDY_NOTES_HEADER}\n# remember to rotate this")


def test_tidy_plan_shows_counts_and_a_masked_key_name_diff(root, capsys):
    write(root / ".env", f"APP_PORT={SENTINEL}\nAPP_ENV=\nOLD={SENTINEL}\n")
    run(root, "--tidy", "--dry-run")
    out = capsys.readouterr().out
    assert "keys reordered: 1" in out and "key-name diff" in out
    assert "+APP_ENV=" in out and "-APP_ENV=" in out  # empty stays empty
    assert "APP_PORT=***" in out and SENTINEL not in out
    assert read(root / ".env") == f"APP_PORT={SENTINEL}\nAPP_ENV=\nOLD={SENTINEL}\n"
    assert not backups(root)


def test_tidy_always_writes_a_backup_and_asks_before_applying(root, monkeypatch):
    write(root / ".env", "APP_PORT=1\nAPP_ENV=dev\n")
    answers(monkeypatch, "n", "")  # no secrets, Enter at the confirmation
    run(root, "--tidy")
    assert read(root / ".env") == "APP_PORT=1\nAPP_ENV=dev\n" and not backups(root)
    tidy(root)
    assert read(backups(root)[-1]) == "APP_PORT=1\nAPP_ENV=dev\n"


def test_tidy_values_never_appear_in_any_output(root, monkeypatch, capsys):
    write(
        root / ".env",
        f"APP_PORT={SENTINEL}\nAPP_PORT={SENTINEL}\nOLD={SENTINEL}\nSECRET_KEY={SENTINEL}\n",
    )
    answers(monkeypatch, "y", "y")  # drop OLD, apply
    run(root, "--tidy")
    captured = capsys.readouterr()
    assert SENTINEL not in captured.out + captured.err


# ---- review fixes: multi-line values, backups, warnings ------------------------------

PEM = 'PRIVATE="-----BEGIN KEY-----\n# not a comment\nline two  \n-----END KEY-----"'
JSON_VALUE = f'APP_ENV=\'{{\n  "token": "{SENTINEL}"\n}}\''


def test_tidy_keeps_multiline_quoted_values_whole_and_in_place(root):
    write(root / ".env.example", TIDY_EXAMPLE + "PRIVATE=\n")
    write(root / ".env", f"{PEM}\n{JSON_VALUE}\n")
    tidy(root)
    result = read(root / ".env")
    assert PEM in result and JSON_VALUE in result
    assert result.index("APP_ENV=") < result.index("PRIVATE=")
    first = result
    tidy(root)
    assert read(root / ".env") == first


def test_tidy_does_not_mistake_value_lines_for_notes_or_strays(root, capsys):
    write(root / ".env", f"{PEM}\nAPP_ENV=dev\n")
    run(root, "--tidy", "--dry-run")
    assert "REFUSED" not in capsys.readouterr().out
    tidy(root)
    assert read(root / ".env").count("# not a comment") == 1


def test_tidy_refuses_a_file_with_unclassifiable_lines_and_prints_line_numbers_only(root, capsys):
    text = f"APP_ENV=dev\nthis is garbage {SENTINEL}\n\nAPP_PORT=1\nmore garbage\n"
    write(root / ".env", text)
    tidy(root)
    out = capsys.readouterr().out
    assert "REFUSED" in out and "2, 5" in out and SENTINEL not in out and "garbage" not in out
    assert read(root / ".env") == text and not backups(root)


def test_sync_mode_treats_a_multiline_value_as_one_declaration(root):
    write(root / ".env", f"{EXAMPLE}OLD=1\n{PEM.replace('PRIVATE', 'OLD2')}\nADV_SUBQUERIES=1\n")
    run(root, "--yes", "--remove-extra")
    result = read(root / ".env")
    assert "OLD2" not in result and "line two" not in result and "END KEY" not in result
    assert "ADV_SUBQUERIES=1" in result and "OLD=" not in result


def test_set_value_replaces_a_whole_multiline_declaration():
    text = f"A=1\n{PEM.replace('PRIVATE', 'SECRET_KEY')}\nB=2\n"
    result = sync_env.set_value(text, "SECRET_KEY", "new")
    assert result == "A=1\nSECRET_KEY=new\nB=2\n"


def test_each_run_writes_its_own_timestamped_backup_and_prints_the_name(root, capsys):
    write(root / ".env", "APP_PORT=1\nAPP_ENV=dev\n")
    tidy(root)
    first = backups(root)
    assert len(first) == 1 and first[0].name in capsys.readouterr().out
    write(root / ".env", "APP_PORT=2\nAPP_ENV=dev\n")
    tidy(root)
    both = backups(root)
    assert len(both) == 2 and read(both[0]) == "APP_PORT=1\nAPP_ENV=dev\n"
    assert re.fullmatch(r"\.env\.bak-\d{8}T\d{6}(-\d+)?", both[0].name)


def test_a_differing_shared_secret_is_warned_by_name_and_file_only(tmp_path, capsys):
    write(tmp_path / ".env.example", "DISCORD_WORKLOAD_JWT_SECRET=replace_with_x\n")
    write(tmp_path / "discord/.env.example", "CORE_RAG_WORKLOAD_JWT_SECRET=replace_with_x\n")
    write(tmp_path / ".env", f"DISCORD_WORKLOAD_JWT_SECRET={SENTINEL}-one\n")
    write(tmp_path / "discord/.env", f"CORE_RAG_WORKLOAD_JWT_SECRET={SENTINEL}-two\n")
    sync_env.main(["--root", str(tmp_path), "--yes", "--generate-secrets"])
    out = capsys.readouterr().out
    assert "WARNING" in out and "DISCORD_WORKLOAD_JWT_SECRET (.env)" in out
    assert "CORE_RAG_WORKLOAD_JWT_SECRET (discord/.env)" in out and SENTINEL not in out


def test_removing_a_key_also_removes_the_comment_block_right_above_it(root):
    write(
        root / ".env",
        EXAMPLE + "# header kept\n\n# about old\n# more about old\nOLD=1\nADV_SUBQUERIES=1\n",
    )
    run(root, "--yes", "--remove-extra")
    result = read(root / ".env")
    assert "about old" not in result and "OLD=1" not in result
    assert "# header kept" in result and "ADV_SUBQUERIES=1" in result


def test_comment_removal_stops_at_banners_and_other_assignments(root):
    write(
        root / ".env",
        EXAMPLE + "# -- section --\n# note\nOLD=1\nKNOWLEDGE_CORPUS_VERSION=2\n# own\nGONE=3\n",
    )
    run(root, "--yes", "--remove-extra")
    result = read(root / ".env")
    assert "# -- section --" in result and "# note" not in result
    assert "KNOWLEDGE_CORPUS_VERSION=2" in result and "# own" not in result


def test_tidy_keeps_trailing_spaces_of_assignments_but_strips_comments(root):
    write(root / ".env", 'APP_ENV="x"  \nAPP_PORT=1 \n# my note   \n')
    tidy(root)
    result = read(root / ".env")
    assert 'APP_ENV="x"  \n' in result and "APP_PORT=1 \n" in result
    assert "# my note\n" in result and "# my note " not in result
    first = result
    tidy(root)
    assert read(root / ".env") == first


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
@pytest.mark.parametrize("target", ["", "discord/", "frontend/"])
def test_env_backups_are_git_ignored_for_every_target(tmp_path, target):
    gitignore = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
    write(tmp_path / ".gitignore", gitignore)
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    env = tmp_path / target / ".env"
    name = sync_env.backup_path(env, datetime(2026, 12, 8, 1, 2, 3, tzinfo=UTC)).name
    for filename in (name, ".env.bak"):
        result = subprocess.run(
            ["git", "-C", str(tmp_path), "check-ignore", "-q", f"{target}{filename}"],
            check=False,
        )
        assert result.returncode == 0, f"{target}{filename} is not ignored"
