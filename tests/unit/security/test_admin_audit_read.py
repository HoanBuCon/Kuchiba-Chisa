"""Read, verify and export of the admin audit log (SEC-ADM-007, SEC-ADM-011)."""

from __future__ import annotations

import json
import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.application.dependencies import get_admin_audit_log, get_admin_mfa_service
from app.domain.interfaces.audit import AuditQuery, IAdminAuditLog
from app.domain.models.rbac import ROLE_PERMISSIONS, Permission, Role
from app.domain.services.audit_chain import (
    GENESIS_HASH,
    AuditRecord,
    ChainVerification,
    canonical_payload,
    compute_hash,
    verify_chain,
)
from app.domain.value_objects.principal import PrincipalContext
from app.infrastructure.database.engine import get_db_session
from app.interface.api.dependencies.security import (
    get_current_principal,
    get_effective_permissions,
)
from app.interface.api.routes import admin_audit

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
ADMIN_ID = str(uuid.uuid4())
SESSION_ID = uuid.uuid4()
RANGE = {"since": "2026-12-01T00:00:00+00:00", "until": "2026-12-02T00:00:00+00:00"}
EXPORT = {**RANGE, "reason": "quarterly review"}


def _chain(count: int) -> list[AuditRecord]:
    records: list[AuditRecord] = []
    prev = GENESIS_HASH
    for seq in range(1, count + 1):
        fields: dict[str, Any] = {
            "actor": "admin-1" if seq % 2 else "admin-2",
            "action": "role.grant" if seq % 2 else "role.revoke",
            "target": f"account:{seq}",
            "reason": "beta tester",
            "request_id": None,
            "created_at": NOW + timedelta(seconds=seq),
            "detail": {"role": "chia_con", "expires_at": None, "authz_ver_after": seq},
        }
        digest = compute_hash(prev, canonical_payload(**fields))
        records.append(AuditRecord(seq=seq, prev_hash=prev, hash=digest, **fields))
        prev = digest
    return records


class _MemoryLog(IAdminAuditLog):
    def __init__(self, records: list[AuditRecord]) -> None:
        self.records = records
        self.exports: list[dict[str, Any]] = []

    async def list_page(
        self, session: Any, query: AuditQuery, after_seq: int, limit: int
    ) -> list[AuditRecord]:
        def matches(row: AuditRecord) -> bool:
            return (
                row.seq > after_seq
                and query.action in (None, row.action)
                and query.actor in (None, row.actor)
                and query.target in (None, row.target)
                and (query.since is None or row.created_at >= query.since)
                and (query.until is None or row.created_at < query.until)
            )

        return [row for row in self.records if matches(row)][:limit]

    async def verify(self, session: Any) -> ChainVerification:
        return verify_chain(self.records)

    async def record_export(self, session: Any, **fields: Any) -> None:
        self.exports.append(fields)


class _StepUp:
    def __init__(self, fresh: bool) -> None:
        self.fresh = fresh

    async def has_fresh_step_up(self, session: Any, account_id: Any, session_id: Any) -> bool:
        return self.fresh


def _client(
    role: Role, log: _MemoryLog, *, step_up: bool = True, permissions: frozenset | None = None
) -> TestClient:
    app = FastAPI()
    app.include_router(admin_audit.router, prefix="/api/v2")
    principal = PrincipalContext(
        subject_id=ADMIN_ID,
        tenant_id=None,
        channel_id=None,
        source="web",
        kind="user",
        scopes=frozenset({"chat:write"}),
        authentication="account",
        session_id=str(SESSION_ID),
        authz_ver=1,
    )

    async def no_session():
        yield None

    app.dependency_overrides[get_current_principal] = lambda: principal
    app.dependency_overrides[get_effective_permissions] = lambda: (
        permissions if permissions is not None else ROLE_PERMISSIONS[role]
    )
    app.dependency_overrides[get_admin_audit_log] = lambda: log
    app.dependency_overrides[get_admin_mfa_service] = lambda: _StepUp(step_up)
    app.dependency_overrides[get_db_session] = no_session
    return TestClient(app)


def test_only_admin_holds_the_audit_permissions() -> None:
    for role in (Role.GUEST, Role.MEMBER, Role.CHIA_CON):
        assert Permission.AUDIT_READ not in ROLE_PERMISSIONS[role]
        assert Permission.AUDIT_EXPORT not in ROLE_PERMISSIONS[role]
    assert Permission.AUDIT_READ.value == "audit:read"
    assert Permission.AUDIT_EXPORT.value == "audit:export"
    assert {Permission.AUDIT_READ, Permission.AUDIT_EXPORT} <= ROLE_PERMISSIONS[Role.ADMIN]


@pytest.mark.parametrize("role", [Role.MEMBER, Role.CHIA_CON])
@pytest.mark.parametrize("path", ["/admin/audit", "/admin/audit/verify", "/admin/audit/export"])
def test_non_admin_gets_403(role, path) -> None:
    log = _MemoryLog(_chain(2))

    response = _client(role, log).get(f"/api/v2{path}", params=EXPORT)

    assert response.status_code == 403
    assert log.exports == []


def test_read_permission_alone_cannot_export() -> None:
    log = _MemoryLog(_chain(2))
    client = _client(Role.ADMIN, log, permissions=frozenset({Permission.AUDIT_READ}))

    assert client.get("/api/v2/admin/audit").status_code == 200
    assert client.get("/api/v2/admin/audit/export", params=EXPORT).status_code == 403


def test_pagination_is_stable_by_seq_cursor() -> None:
    client = _client(Role.ADMIN, _MemoryLog(_chain(5)))

    first = client.get("/api/v2/admin/audit", params={"limit": 2}).json()
    second = client.get(
        "/api/v2/admin/audit", params={"limit": 2, "after_seq": first["next_cursor"]}
    ).json()
    last = client.get(
        "/api/v2/admin/audit", params={"limit": 2, "after_seq": second["next_cursor"]}
    ).json()

    assert [i["seq"] for i in first["items"]] == [1, 2]
    assert [i["seq"] for i in second["items"]] == [3, 4]
    assert [i["seq"] for i in last["items"]] == [5]
    assert last["next_cursor"] is None


def test_new_rows_do_not_shift_earlier_pages() -> None:
    log = _MemoryLog(_chain(3))
    client = _client(Role.ADMIN, log)
    before = client.get("/api/v2/admin/audit", params={"limit": 2}).json()

    log.records = _chain(6)
    after = client.get("/api/v2/admin/audit", params={"limit": 2}).json()

    assert before["items"] == after["items"]


def test_filters_by_action_actor_target_and_time() -> None:
    client = _client(Role.ADMIN, _MemoryLog(_chain(6)))

    def seqs(**params: str) -> list[int]:
        body = client.get("/api/v2/admin/audit", params=params).json()
        return [i["seq"] for i in body["items"]]

    assert seqs(action="role.revoke") == [2, 4, 6]
    assert seqs(actor="admin-1") == [1, 3, 5]
    assert seqs(target="account:4") == [4]
    assert seqs(since="2026-12-01T12:00:03+00:00", until="2026-12-01T12:00:05+00:00") == [3, 4]


@pytest.mark.parametrize(
    "params", [{"limit": 0}, {"limit": 201}, {"after_seq": -1}, {"since": "2026-12-01T00:00:00"}]
)
def test_invalid_query_parameters_are_422(params) -> None:
    assert (
        _client(Role.ADMIN, _MemoryLog([])).get("/api/v2/admin/audit", params=params).status_code
        == 422
    )


def test_listing_exposes_audit_fields_only() -> None:
    item = _client(Role.ADMIN, _MemoryLog(_chain(1))).get("/api/v2/admin/audit").json()["items"][0]

    assert set(item) == {
        "seq", "created_at", "actor", "action", "target", "reason",
        "request_id", "detail", "prev_hash", "hash",
    }  # fmt: skip


def test_verify_reports_an_intact_chain() -> None:
    body = _client(Role.ADMIN, _MemoryLog(_chain(3))).get("/api/v2/admin/audit/verify").json()

    assert body == {"checked": 3, "intact": True, "first_broken_seq": None}


def test_verify_reports_a_tampered_row() -> None:
    records = _chain(4)
    records[1] = replace(records[1], reason="edited after the fact")

    body = _client(Role.ADMIN, _MemoryLog(records)).get("/api/v2/admin/audit/verify").json()

    assert body["intact"] is False
    assert body["first_broken_seq"] == 2


def test_export_without_a_fresh_step_up_is_401_and_not_audited() -> None:
    log = _MemoryLog(_chain(2))

    response = _client(Role.ADMIN, log, step_up=False).get(
        "/api/v2/admin/audit/export", params=EXPORT
    )

    assert response.status_code == 401
    assert response.json()["detail"] == {"code": "step_up_required"}
    assert log.exports == []


def test_export_requires_a_reason_and_a_range() -> None:
    client = _client(Role.ADMIN, _MemoryLog(_chain(2)))

    assert client.get("/api/v2/admin/audit/export", params=RANGE).status_code == 422
    assert (
        client.get(
            "/api/v2/admin/audit/export", params={"reason": "x", "since": RANGE["since"]}
        ).status_code
        == 422
    )


def test_export_is_audited_with_actor_reason_and_counts() -> None:
    log = _MemoryLog(_chain(3))

    response = _client(Role.ADMIN, log).get("/api/v2/admin/audit/export", params=EXPORT)

    assert response.status_code == 200
    (event,) = log.exports
    assert event["actor"] == ADMIN_ID
    assert event["reason"] == "quarterly review"
    assert event["detail"]["rows"] == 3
    assert event["detail"]["format"] == "csv"
    assert event["detail"]["chain_intact"] is True


def test_csv_export_carries_rows_hashes_and_chain_headers() -> None:
    response = _client(Role.ADMIN, _MemoryLog(_chain(2))).get(
        "/api/v2/admin/audit/export", params=EXPORT
    )

    lines = response.text.strip().splitlines()
    assert response.headers["content-type"].startswith("text/csv")
    assert response.headers["x-audit-chain-intact"] == "true"
    assert response.headers["x-audit-chain-checked"] == "2"
    assert lines[0].startswith("seq,created_at,actor,action,target,reason")
    assert len(lines) == 3


def test_csv_export_neutralizes_spreadsheet_formulas() -> None:
    records = _chain(1)
    records[0] = replace(records[0], reason='=HYPERLINK("http://evil")')

    response = _client(Role.ADMIN, _MemoryLog(records)).get(
        "/api/v2/admin/audit/export", params=EXPORT
    )

    assert "'=HYPERLINK" in response.text


def test_jsonl_export_leads_with_the_chain_verification_of_a_tampered_log() -> None:
    records = _chain(3)
    records[2] = replace(records[2], actor="forged")

    response = _client(Role.ADMIN, _MemoryLog(records)).get(
        "/api/v2/admin/audit/export", params={**EXPORT, "format": "jsonl"}
    )

    lines = [json.loads(line) for line in response.text.strip().splitlines()]
    assert lines[0] == {
        "chain_verification": {"checked": 3, "intact": False, "first_broken_seq": 3}
    }
    assert [row["seq"] for row in lines[1:]] == [1, 2, 3]
    assert response.headers["x-audit-chain-intact"] == "false"
    assert response.headers["x-audit-chain-first-broken-seq"] == "3"


def test_export_rejects_an_unknown_format() -> None:
    response = _client(Role.ADMIN, _MemoryLog([])).get(
        "/api/v2/admin/audit/export", params={**EXPORT, "format": "xml"}
    )

    assert response.status_code == 422


def test_export_over_the_row_cap_is_refused_before_auditing(monkeypatch) -> None:
    monkeypatch.setattr(admin_audit, "MAX_EXPORT_ROWS", 2)
    log = _MemoryLog(_chain(3))

    response = _client(Role.ADMIN, log).get("/api/v2/admin/audit/export", params=EXPORT)

    assert response.status_code == 422
    assert response.json()["detail"] == {"code": "range_too_large"}
    assert log.exports == []


class _RecordingSession:
    def __init__(self) -> None:
        self.added: list[Any] = []

    async def execute(self, *_: Any, **__: Any) -> None:
        return None

    async def scalar(self, *_: Any, **__: Any) -> str | None:
        return "b" * 64

    def add(self, instance: Any) -> None:
        self.added.append(instance)

    async def flush(self) -> None:
        return None


@pytest.mark.asyncio
async def test_postgres_log_appends_a_chained_export_row() -> None:
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.infrastructure.security.postgres_role_audit import PostgresAdminAuditLog

    class Session(_RecordingSession, AsyncSession):
        pass

    session = Session()
    await PostgresAdminAuditLog().record_export(
        session, actor=ADMIN_ID, reason="review", request_id=None, at=NOW, detail={"rows": 3}
    )

    (row,) = session.added
    assert (row.action, row.target, row.prev_hash) == ("audit.export", "audit:export", "b" * 64)
    assert row.hash == compute_hash(
        "b" * 64,
        canonical_payload(
            actor=ADMIN_ID,
            action="audit.export",
            target="audit:export",
            reason="review",
            request_id=None,
            created_at=NOW,
            detail={"rows": 3},
        ),
    )
