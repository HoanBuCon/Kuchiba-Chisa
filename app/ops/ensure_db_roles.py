"""Set the login password of the Discord bot's Postgres role from its Docker secret (SEC-2).

Runs after `alembic upgrade head` on every `migrate` run, so rotation is: change the secret, rerun
migrate. The role itself (NOLOGIN, table grants) comes from the Alembic migration; migrations read
no secrets. Without a secret the role stays NOLOGIN and the bot cannot connect.
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

from sqlalchemy import text

from app.shared.utils.logger import get_logger

log = get_logger(__name__)

BOT_ROLE = "chisa_bot"
PASSWORD_FILE_ENV = "CHISA_BOT_DB_PASSWORD_FILE"

# The server quotes the literal; the password never appears in our SQL text or logs.
_BUILD_ALTER_ROLE = text(
    f"SELECT format('ALTER ROLE {BOT_ROLE} LOGIN PASSWORD %L', CAST(:password AS text))"
)


def read_login_password(path: str | None) -> str | None:
    if not path:
        return None
    return Path(path).read_text(encoding="utf-8").strip() or None


async def ensure_bot_role_login(
    session_factory: Callable[[], Any], password_file: str | None
) -> bool:
    """Returns True when the role was given a login password, False when it stays NOLOGIN."""
    password = read_login_password(password_file)
    if password is None:
        log.warning("Discord bot role password secret missing; role stays NOLOGIN", role=BOT_ROLE)
        return False
    async with session_factory() as session:
        alter = (await session.execute(_BUILD_ALTER_ROLE, {"password": password})).scalar_one()
        # Raw driver SQL: text() would read ':' inside the quoted literal as a bind parameter.
        connection = await session.connection()
        await connection.exec_driver_sql(alter)
        await session.commit()
    log.info("Discord bot role login enabled", role=BOT_ROLE)
    return True


async def main() -> int:
    from app.infrastructure.database.engine import AsyncSessionFactory, engine

    try:
        await ensure_bot_role_login(AsyncSessionFactory, os.environ.get(PASSWORD_FILE_ENV))
    finally:
        await engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
