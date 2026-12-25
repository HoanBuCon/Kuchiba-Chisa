"""The account erasure job, its delayed enqueue and the operator path (P-1, REL-004)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.domain.models.background_job import (
    BackgroundJobSubmission,
    BackgroundJobType,
    ClaimedBackgroundJob,
)
from app.infrastructure.background.account_erasure_handler import (
    AccountErasureIncompleteError,
    AccountErasureJobHandler,
)
from app.infrastructure.background.job_handlers import DurableJobPayloadError
from app.infrastructure.database.repositories import background_job_queue as queue_module
from app.ops import account_erasure_cli

ACCOUNT_ID = uuid.uuid4()
TICKET = uuid.uuid4()


class _Session:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *_: object) -> None:
        return None


def _job(payload: dict | None = None) -> ClaimedBackgroundJob:
    now = datetime.now(UTC)
    return ClaimedBackgroundJob(
        job_id=uuid.uuid4(),
        job_type=BackgroundJobType.ACCOUNT_ERASURE,
        idempotency_key=f"account-erasure:{TICKET}",
        payload={"deletion_ticket": str(TICKET)} if payload is None else payload,
        payload_version=1,
        principal_id=uuid.uuid4(),
        tenant_id=None,
        attempt_count=1,
        max_attempts=10,
        lease_owner="worker-a",
        lease_token=uuid.uuid4(),
        lease_expires_at=now + timedelta(minutes=5),
    )


class _World:
    def __init__(self, *statuses: str, email_verified: bool = True) -> None:
        self.accounts = {
            TICKET: SimpleNamespace(
                id=ACCOUNT_ID, email="senpai@example.test", email_verified=email_verified
            )
        }
        outcomes = iter(statuses or ("completed",))

        async def execute(_session, _account_id):
            status = next(outcomes)
            if status == "completed":
                self.accounts.clear()
            return {"status": status}

        self.erase = SimpleNamespace(execute=AsyncMock(side_effect=execute))
        self.dispatcher = SimpleNamespace(deliver=AsyncMock())

        async def by_ticket(ticket):
            return self.accounts.get(ticket)

        self.handler = AccountErasureJobHandler(
            _Session,
            lambda _: SimpleNamespace(get_by_deletion_ticket=by_ticket),
            self.erase,
            self.dispatcher,
        )


@pytest.mark.asyncio
async def test_the_same_job_delivered_twice_erases_and_mails_once() -> None:
    world = _World()

    await world.handler.handle(_job())
    await world.handler.handle(_job())

    world.erase.execute.assert_awaited_once()
    assert world.erase.execute.await_args.args[1] == ACCOUNT_ID
    [sent] = [call.args[0] for call in world.dispatcher.deliver.await_args_list]
    assert (sent.kind, sent.to) == ("deletion_completed", "senpai@example.test")


@pytest.mark.asyncio
async def test_a_cancelled_ticket_is_a_no_op() -> None:
    world = _World()
    world.accounts.clear()

    await world.handler.handle(_job())

    world.erase.execute.assert_not_awaited()
    world.dispatcher.deliver.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_partial_erasure_fails_the_job_until_it_completes() -> None:
    world = _World("retry_required", "completed")

    with pytest.raises(AccountErasureIncompleteError):
        await world.handler.handle(_job())
    world.dispatcher.deliver.assert_not_awaited()
    await world.handler.handle(_job())

    world.dispatcher.deliver.assert_awaited_once()


@pytest.mark.asyncio
async def test_an_unverified_address_gets_no_mail() -> None:
    world = _World(email_verified=False)

    await world.handler.handle(_job())

    world.dispatcher.deliver.assert_not_awaited()


@pytest.mark.parametrize("payload", [{}, {"deletion_ticket": "not-a-uuid"}])
@pytest.mark.asyncio
async def test_a_malformed_payload_is_refused(payload) -> None:
    with pytest.raises(DurableJobPayloadError):
        await _World().handler.handle(_job(payload))


@pytest.mark.parametrize("delay", [None, timedelta(days=7)])
@pytest.mark.asyncio
async def test_the_queue_honours_available_at(monkeypatch, delay) -> None:
    added = []
    session = MagicMock()
    session.begin_nested.return_value = _Session()
    session.add = added.append
    session.flush = AsyncMock()
    queue = queue_module.PostgresDurableBackgroundJobQueue(MagicMock())
    later = datetime.now(UTC) + delay if delay else None
    before = datetime.now(UTC)
    monkeypatch.setattr(queue_module, "_require_async_session", lambda value: value)

    await queue.enqueue(
        session,
        BackgroundJobSubmission(
            job_type=BackgroundJobType.ACCOUNT_ERASURE,
            idempotency_key="account-erasure:one",
            payload={},
            principal_id=uuid.uuid4(),
            available_at=later,
        ),
    )

    [model] = added
    assert model.available_at == later if later else model.available_at >= before


def _cli(admin: bool = False, exists: bool = True, status: str = "completed"):
    calls: list[str] = []
    records = SimpleNamespace(holds_admin_role=AsyncMock(return_value=admin))
    erase = SimpleNamespace(
        execute=AsyncMock(side_effect=lambda *_: calls.append("erase") or {"status": status})
    )
    session = SimpleNamespace(commit=AsyncMock(side_effect=lambda: calls.append("commit")))
    doubles = dict(
        account_exists=AsyncMock(return_value=exists),
        records=records,
        audit=AsyncMock(side_effect=lambda *_, **__: calls.append("audit")),
        erase=erase,
        forget_authority=AsyncMock(),
    )
    return session, doubles, calls


@pytest.mark.asyncio
async def test_the_operator_erasure_is_audited_before_it_runs() -> None:
    session, doubles, calls = _cli()

    code = await account_erasure_cli.run_erasure(session, ACCOUNT_ID, "legal request", **doubles)

    assert code == account_erasure_cli.EXIT_OK
    assert calls == ["audit", "commit", "erase"]
    audit = doubles["audit"].await_args.kwargs
    assert audit["actor"].startswith("cli:") and audit["account_id"] == ACCOUNT_ID
    assert audit["reason"] == "legal request"
    doubles["forget_authority"].assert_awaited_once_with(ACCOUNT_ID)


@pytest.mark.parametrize(
    "setup", [{"admin": True}, {"exists": False}], ids=["admin", "unknown"]
)
@pytest.mark.asyncio
async def test_the_operator_path_refuses_without_touching_anything(setup) -> None:
    session, doubles, calls = _cli(**setup)

    code = await account_erasure_cli.run_erasure(session, ACCOUNT_ID, "legal request", **doubles)

    assert code == account_erasure_cli.EXIT_REFUSED and calls == []


@pytest.mark.asyncio
async def test_an_incomplete_operator_erasure_exits_non_zero() -> None:
    session, doubles, _ = _cli(status="retry_required")

    code = await account_erasure_cli.run_erasure(session, ACCOUNT_ID, "legal request", **doubles)

    assert code == account_erasure_cli.EXIT_RETRY
    doubles["erase"].execute.assert_awaited_once()


def test_the_cli_needs_a_reason() -> None:
    with pytest.raises(SystemExit):
        account_erasure_cli.build_parser().parse_args(["--account-id", str(ACCOUNT_ID)])
