"""Erase one account on a legal request, from the server shell (SEC-ADM-011, P-1).

Usage (on the server, never through the API):
    scripts/ops/app_python.sh -m app.ops.account_erasure_cli --account-id <uuid> --reason "<why>"

There is no grace period. An account holding the admin role is refused; revoke it first with
``app.ops.admin_role_cli``. A run that exits 3 is safe to repeat.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
import uuid
from collections.abc import Awaitable, Callable, Sequence
from datetime import UTC, datetime
from typing import Any

from app.application.usecases.erase_account import EraseAccountUseCase
from app.domain.interfaces.account_erasure import IAccountErasure
from app.ops.admin_role_cli import cli_actor, refuse_inside_api_process

EXIT_OK = 0
EXIT_REFUSED = 2
EXIT_RETRY = 3


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Erase one account and everything it owns.")
    parser.add_argument("--account-id", type=uuid.UUID, required=True)
    parser.add_argument("--reason", required=True)
    return parser


async def run_erasure(
    session: Any,
    account_id: uuid.UUID,
    reason: str,
    *,
    account_exists: Callable[[uuid.UUID], Awaitable[bool]],
    records: IAccountErasure,
    audit: Callable[..., Awaitable[None]],
    erase: EraseAccountUseCase,
    forget_authority: Callable[[uuid.UUID], Awaitable[None]],
) -> int:
    if not reason.strip():
        return _refuse("a reason is required")
    if not await account_exists(account_id):
        return _refuse("no account has this id")
    if await records.holds_admin_role(account_id):
        return _refuse("revoke the admin role first")
    # Committed first, so even an erasure that stops halfway is on record.
    await audit(
        session,
        actor=cli_actor(),
        account_id=account_id,
        reason=reason.strip(),
        at=datetime.now(UTC),
    )
    await session.commit()
    outcome = await erase.execute(session, account_id)
    await forget_authority(account_id)
    if outcome["status"] != "completed":
        sys.stderr.write("erasure is incomplete, run the command again" + os.linesep)
        return EXIT_RETRY
    sys.stdout.write(f"erased {account_id}" + os.linesep)
    return EXIT_OK


def _refuse(why: str) -> int:
    sys.stderr.write(f"refused: {why}" + os.linesep)
    return EXIT_REFUSED


async def _execute(args: argparse.Namespace) -> int:
    from app.account_deletion_wiring import (
        get_erase_account_use_case,
        get_request_account_deletion_use_case,
    )
    from app.infrastructure.database.engine import AsyncSessionFactory
    from app.infrastructure.database.repositories.account_erasure import SqlAlchemyAccountErasure
    from app.infrastructure.database.repositories.account_repository import (
        SqlAlchemyAccountRepository,
    )
    from app.infrastructure.security.postgres_role_audit import record_account_erasure

    async with AsyncSessionFactory() as session:
        return await run_erasure(
            session,
            args.account_id,
            args.reason,
            account_exists=SqlAlchemyAccountRepository(session).account_exists,
            records=SqlAlchemyAccountErasure(session),
            audit=record_account_erasure,
            erase=get_erase_account_use_case(),
            forget_authority=get_request_account_deletion_use_case().forget_authority,
        )


def main(argv: Sequence[str] | None = None) -> int:
    refuse_inside_api_process()
    args = build_parser().parse_args(argv)
    return asyncio.run(_execute(args))


if __name__ == "__main__":
    raise SystemExit(main())
