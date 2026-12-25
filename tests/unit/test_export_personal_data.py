"""Self data export (P-2, data:export_self): scope, archive, limits, ownership and expiry."""

from __future__ import annotations

import json
import os
import uuid
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql

from app.application.security.memory_subject import guild_member_key
from app.application.usecases.export_personal_data import (
    DataExportUseCase,
    ExportFiles,
    ExportPersonalDataUseCase,
    ExportTooLargeError,
)
from app.domain.interfaces.personal_data_export import DataExportJobView, DataExportState
from app.domain.models.background_job import BackgroundJobType
from app.domain.models.rbac import Permission
from app.domain.value_objects.principal import PrincipalContext
from app.infrastructure.background.export_retention import ExportFilePurger
from app.infrastructure.database.engine import get_db_session
from app.infrastructure.database.repositories.personal_data_export import (
    PAGE_SIZE,
    SqlAlchemyPersonalDataReader,
)
from app.interface.api.dependencies.security import get_effective_permissions
from app.interface.api.routes.v2 import exports
from app.interface.api.routes.v2.common import owner_principal
from app.shared.utils.user_identity import normalize_user_id, normalize_user_id_str
from tests.unit.export_support import (
    ACCOUNT_ID,
    DISCORD_ID,
    GUILD_SCOPES,
    recorded_selects,
    recording_session,
)

NOW = datetime(2026, 12, 26, 12, 0, tzinfo=UTC)
TTL = timedelta(hours=48)


def _owned_values() -> set[str]:
    keys = [DISCORD_ID, *(guild_member_key(s, DISCORD_ID) for s in GUILD_SCOPES if s != "DM")]
    owners = {str(ACCOUNT_ID), *(normalize_user_id_str(key) for key in keys)}
    return owners | {DISCORD_ID}


def _bound(statement) -> set[str]:
    values: set[str] = set()
    for value in statement.compile(dialect=postgresql.dialect()).params.values():
        values |= {str(v) for v in value} if isinstance(value, list | tuple) else {str(value)}
    return values


@pytest.mark.asyncio
async def test_every_select_is_scoped_to_the_member() -> None:
    owned = _owned_values()
    constants = {"discord", "user", str(PAGE_SIZE)}
    statements = await recorded_selects()
    assert len(statements) > 20
    for statement in statements:
        assert _bound(statement) - constants <= owned, str(statement)
        assert _bound(statement) & owned, str(statement)


@pytest.mark.asyncio
async def test_unlinked_member_reads_no_discord_table() -> None:
    statements = await recorded_selects(linked=False)
    tables = {statement.get_final_froms()[0].name for statement in statements}
    assert not tables & {"discord_users", "discord_interactions", "guild_settings"}


@pytest.mark.asyncio
async def test_pages_continue_after_the_last_key() -> None:
    page = [{"id": uuid.UUID(int=i), "user_id": ACCOUNT_ID} for i in range(PAGE_SIZE)]
    statements = await recorded_selects(rows={"messages": [page, []]})
    messages = [s for s in statements if s.get_final_froms()[0].name == "messages"]
    assert len(messages) == 2
    assert str(uuid.UUID(int=PAGE_SIZE - 1)) in _bound(messages[1])


def _use_case(files: ExportFiles, max_bytes: int = 1_000_000) -> ExportPersonalDataUseCase:
    return ExportPersonalDataUseCase(
        SqlAlchemyPersonalDataReader, files, max_bytes, clock=lambda: NOW
    )


@pytest.mark.asyncio
async def test_archive_holds_manifest_readme_parts_and_threads(tmp_path: Path) -> None:
    files, export_id, thread_id = ExportFiles(tmp_path), uuid.uuid4(), uuid.uuid4()
    turn = {"id": uuid.uuid4(), "thread_id": thread_id, "question": "xin chào", "created_at": NOW}
    source = {"id": uuid.uuid4(), "owner_id": str(ACCOUNT_ID), "approved_by": "another-admin"}
    session = recording_session({"thread_turns": [[turn]], "ingestion_sources": [[source]]})

    await _use_case(files).execute(session, export_id, ACCOUNT_ID)

    with zipfile.ZipFile(files.path(export_id)) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        turns = json.loads(archive.read(f"threads/{thread_id}.json"))
        (stored_source,) = json.loads(archive.read("ingestion_sources.json"))
        names = set(archive.namelist())
    assert {"README.txt", "accounts.json", "threads.json"} <= names
    assert turns[0]["question"] == "xin chào"
    assert turns[0]["created_at"] == "2026-12-26T12:00:00Z"
    assert stored_source == {**stored_source, "owner_id": str(ACCOUNT_ID), "approved_by": None}
    assert manifest["schema_version"] == 1
    assert manifest["generated_at"] == "2026-12-26T12:00:00Z"
    assert {"file": f"threads/{thread_id}.json", "rows": 1} in manifest["parts"]
    assert manifest["excluded"]["accounts.password_hash"]
    assert manifest["excluded"]["admin_audit_events"]


@pytest.mark.asyncio
async def test_an_oversized_export_leaves_no_file(tmp_path: Path) -> None:
    session = recording_session({"messages": [[{"id": uuid.uuid4(), "content": "x" * 500}]]})
    with pytest.raises(ExportTooLargeError):
        await _use_case(ExportFiles(tmp_path), max_bytes=100).execute(
            session, uuid.uuid4(), ACCOUNT_ID
        )
    assert not list(tmp_path.iterdir())


@pytest.mark.asyncio
async def test_sweeper_removes_only_expired_files(tmp_path: Path) -> None:
    old, fresh, partial = tmp_path / "old.zip", tmp_path / "new.zip", tmp_path / "x.zip.tmp"
    for path, age in ((old, 49), (fresh, 47), (partial, 49)):
        path.write_bytes(b"zip")
        stamp = (NOW - timedelta(hours=age)).timestamp()
        os.utime(path, (stamp, stamp))

    assert await ExportFilePurger(ExportFiles(tmp_path), TTL).purge_batch(NOW, 10) == 2
    assert list(tmp_path.iterdir()) == [fresh]


class _Jobs:
    """In-memory job rows keyed by account, as the durable queue would hold them."""

    def __init__(self) -> None:
        self.rows: list[tuple[uuid.UUID, DataExportJobView]] = []
        self.submissions: list = []

    def add(self, account: uuid.UUID, state: DataExportState, age: timedelta) -> uuid.UUID:
        done = NOW - age if state is DataExportState.READY else None
        view = DataExportJobView(uuid.uuid4(), state, NOW - age, done)
        self.rows.insert(0, (account, view))
        return view.id

    async def lock(self, account_id):
        return None

    async def ensure_owner(self, account_id):
        return None

    async def recent(self, account_id, since):
        return [v for a, v in self.rows if a == account_id and v.created_at >= since]

    async def get(self, account_id, export_id):
        return next((v for a, v in self.rows if a == account_id and v.id == export_id), None)

    async def enqueue(self, session, submission):
        self.submissions.append(submission)
        return uuid.uuid4()


def _client(tmp_path: Path, jobs: _Jobs, *, authentication: str = "account") -> TestClient:
    use_case = DataExportUseCase(
        jobs, lambda _: jobs, ExportFiles(tmp_path), ttl=TTL, clock=lambda: NOW
    )
    principal = PrincipalContext(
        subject_id=str(ACCOUNT_ID),
        tenant_id=None,
        channel_id=None,
        source="web",
        kind="workload" if authentication == "workload" else "user",
        scopes=frozenset(),
        authentication=authentication,
    )
    permissions = {Permission.DATA_EXPORT_SELF} if authentication != "anonymous" else set()
    app = FastAPI()
    app.include_router(exports.router, prefix="/api/v2")
    app.dependency_overrides[owner_principal] = lambda: principal
    app.dependency_overrides[get_effective_permissions] = lambda: frozenset(permissions)
    app.dependency_overrides[get_db_session] = lambda: AsyncMock()
    app.dependency_overrides[exports.get_data_export_use_case] = lambda: use_case
    return TestClient(app)


def test_create_queues_a_content_free_job_for_the_account(tmp_path: Path) -> None:
    jobs = _Jobs()
    response = _client(tmp_path, jobs).post("/api/v2/me/exports")
    assert response.status_code == 202
    assert response.json()["status"] == "running"
    (submission,) = jobs.submissions
    assert submission.job_type is BackgroundJobType.DATA_EXPORT
    assert submission.principal_id == normalize_user_id(str(ACCOUNT_ID))
    assert submission.payload == {}
    assert submission.max_attempts == 3


def test_create_joins_the_export_already_running(tmp_path: Path) -> None:
    jobs = _Jobs()
    running = jobs.add(ACCOUNT_ID, DataExportState.RUNNING, timedelta(minutes=1))
    response = _client(tmp_path, jobs).post("/api/v2/me/exports")
    assert response.status_code == 202
    assert response.json()["id"] == str(running)
    assert not jobs.submissions


def test_a_second_export_within_a_day_is_429(tmp_path: Path) -> None:
    jobs = _Jobs()
    jobs.add(ACCOUNT_ID, DataExportState.READY, timedelta(hours=23))
    response = _client(tmp_path, jobs).post("/api/v2/me/exports")
    assert response.status_code == 429
    assert response.headers["Retry-After"] == "3600"
    assert not jobs.submissions


@pytest.mark.parametrize("authentication", ["anonymous", "workload"])
def test_only_a_web_account_exports(tmp_path: Path, authentication: str) -> None:
    client = _client(tmp_path, _Jobs(), authentication=authentication)
    assert client.post("/api/v2/me/exports").status_code == 403
    assert client.get("/api/v2/me/exports").status_code == 403


def test_status_lists_only_unexpired_exports_of_the_caller(tmp_path: Path) -> None:
    jobs = _Jobs()
    jobs.add(ACCOUNT_ID, DataExportState.READY, timedelta(hours=49))
    jobs.add(uuid.uuid4(), DataExportState.READY, timedelta(hours=1))
    mine = jobs.add(ACCOUNT_ID, DataExportState.READY, timedelta(hours=1))
    (tmp_path / f"{mine}.zip").write_bytes(b"12345")

    (listed,) = _client(tmp_path, jobs).get("/api/v2/me/exports").json()

    assert (listed["id"], listed["status"], listed["size_bytes"]) == (str(mine), "ready", 5)
    assert listed["expires_at"] == "2026-12-28T11:00:00Z"


def test_the_owner_downloads_the_zip(tmp_path: Path) -> None:
    jobs = _Jobs()
    export_id = jobs.add(ACCOUNT_ID, DataExportState.READY, timedelta(hours=1))
    (tmp_path / f"{export_id}.zip").write_bytes(b"zip-bytes")
    response = _client(tmp_path, jobs).get(f"/api/v2/me/exports/{export_id}/download")
    assert response.status_code == 200
    assert response.content == b"zip-bytes"
    assert response.headers["content-type"] == "application/zip"
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize(
    ("owner", "state", "age", "expected"),
    [
        (uuid.uuid4(), DataExportState.READY, timedelta(hours=1), 404),
        (ACCOUNT_ID, DataExportState.READY, timedelta(hours=48), 404),
        (ACCOUNT_ID, DataExportState.RUNNING, timedelta(hours=1), 409),
        (ACCOUNT_ID, DataExportState.FAILED, timedelta(hours=1), 409),
    ],
)
def test_download_refusals(tmp_path: Path, owner, state, age, expected) -> None:
    jobs = _Jobs()
    export_id = jobs.add(owner, state, age)
    (tmp_path / f"{export_id}.zip").write_bytes(b"zip-bytes")
    response = _client(tmp_path, jobs).get(f"/api/v2/me/exports/{export_id}/download")
    assert response.status_code == expected


def test_download_of_a_missing_file_is_404(tmp_path: Path) -> None:
    jobs = _Jobs()
    export_id = jobs.add(ACCOUNT_ID, DataExportState.READY, timedelta(hours=1))
    response = _client(tmp_path, jobs).get(f"/api/v2/me/exports/{export_id}/download")
    assert response.status_code == 404
