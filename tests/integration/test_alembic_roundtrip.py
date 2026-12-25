"""STD-DATA-001: every revision not marked restore-only survives downgrade and upgrade."""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import uuid
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
import pytest_asyncio
from alembic import command
from alembic.config import Config
from alembic.script import Script, ScriptDirectory
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import create_async_engine

from app.config.settings import settings
from tests.conftest import _assert_isolated_test_endpoints

ROOT = Path(__file__).resolve().parents[2]
REVERSIBILITY_PREFIX = "Reversibility: "
REVERSIBILITY_CLASSES = {"reversible", "conditional", "restore-only"}
WALK_TIMEOUT_SECONDS = 300


def reversibility(revision: Script) -> str:
    """The class named on the revision's one `Reversibility:` docstring line."""
    classes = [
        line.removeprefix(REVERSIBILITY_PREFIX).split()[0]
        for line in (revision.module.__doc__ or "").splitlines()
        if line.startswith(REVERSIBILITY_PREFIX)
    ]
    assert len(classes) == 1 and classes[0] in REVERSIBILITY_CLASSES, revision.revision
    return classes[0]


def walk_revisions() -> None:
    """Round-trip on the way up, because a restore-only revision blocks any descent past it."""
    config = Config(str(ROOT / "alembic.ini"))
    for revision in reversed(list(ScriptDirectory.from_config(config).walk_revisions())):
        command.upgrade(config, revision.revision)
        if reversibility(revision) == "restore-only":
            continue
        command.downgrade(config, "-1")
        command.upgrade(config, revision.revision)


@pytest_asyncio.fixture
async def scratch_database_url() -> AsyncIterator[str]:
    """A throwaway database, so downgrades never touch the schema other tests share."""
    _assert_isolated_test_endpoints()
    name = f"alembic_roundtrip_{uuid.uuid4().hex}"
    admin = create_async_engine(settings.DATABASE_URL, isolation_level="AUTOCOMMIT")
    try:
        try:
            async with admin.connect() as connection:
                await connection.execute(text(f'CREATE DATABASE "{name}"'))
        except (OSError, OperationalError) as error:
            pytest.skip(f"no PostgreSQL at the isolated test endpoint: {type(error).__name__}")
        yield make_url(settings.DATABASE_URL).set(database=name).render_as_string(
            hide_password=False
        )
        async with admin.connect() as connection:
            await connection.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
    finally:
        await admin.dispose()


async def test_revisions_survive_downgrade_and_upgrade(scratch_database_url: str) -> None:
    # A child process keeps Alembic's logging setup and event loop out of the test session.
    walk = await asyncio.to_thread(
        subprocess.run,
        [sys.executable, "-c", f"from {__name__} import walk_revisions; walk_revisions()"],
        cwd=ROOT,
        env={**os.environ, "DATABASE_URL": scratch_database_url},
        capture_output=True,
        text=True,
        timeout=WALK_TIMEOUT_SECONDS,
    )

    assert walk.returncode == 0, walk.stderr[-4000:]
