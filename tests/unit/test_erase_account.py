"""Account erasure reuses memory erasure, then removes what only the account owns (P-1, P-3)."""

from __future__ import annotations

import hashlib
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from app.application.usecases.erase_account import EraseAccountUseCase
from app.application.usecases.export_personal_data import ExportFiles
from app.domain.interfaces.account_erasure import AdminAccountErasureError
from app.domain.models.ingestion_source import ERASED_SUBJECT
from app.infrastructure.database.repositories.account_erasure import SqlAlchemyAccountErasure
from app.infrastructure.vector.qdrant.qdrant_service import QdrantService

ACCOUNT_ID = uuid.uuid4()
OWNER = str(ACCOUNT_ID)


class _UnitOfWork:
    async def __aenter__(self) -> _UnitOfWork:
        return self

    async def __aexit__(self, exc_type, exc_value, traceback) -> None:
        return None


def _use_case(
    *,
    admin: bool = False,
    memory_status: str = "completed",
    export_ids: list[uuid.UUID] | None = None,
    export_dir: Path = Path("no-exports-here"),
) -> tuple[EraseAccountUseCase, SimpleNamespace]:
    calls: list[str] = []

    def step(name: str, result: object = None) -> AsyncMock:
        return AsyncMock(side_effect=lambda *_: calls.append(name) or result)

    doubles = SimpleNamespace(
        calls=calls,
        memory=SimpleNamespace(
            erase_stores=step(
                "memory", SimpleNamespace(completed=memory_status == "completed")
            )
        ),
        records=SimpleNamespace(
            holds_admin_role=AsyncMock(return_value=admin),
            export_ids=step("export_ids", export_ids or []),
            erase_records=step("records"),
        ),
        jobs=SimpleNamespace(
            create=AsyncMock(return_value=SimpleNamespace(id=uuid.uuid4())), finish=AsyncMock()
        ),
        vectors=SimpleNamespace(delete_user_scoped_lore=step("lore")),
    )
    use_case = EraseAccountUseCase(
        uow_factory=lambda _: _UnitOfWork(),
        clear_user_memory=doubles.memory,
        account_erasure_factory=lambda _: doubles.records,
        erasure_repo_factory=lambda _: doubles.jobs,
        vector_store=doubles.vectors,
        export_files=ExportFiles(export_dir),
    )
    return use_case, doubles


@pytest.mark.asyncio
async def test_account_records_go_last_and_the_run_is_recorded() -> None:
    use_case, doubles = _use_case()

    outcome = await use_case.execute(object(), ACCOUNT_ID)

    assert outcome["status"] == "completed"
    # Read before memory erasure, which cascades the export job rows away.
    assert doubles.calls == ["export_ids", "memory", "lore", "records"]
    doubles.records.erase_records.assert_awaited_once_with(ACCOUNT_ID, OWNER)
    doubles.vectors.delete_user_scoped_lore.assert_awaited_once_with(OWNER)
    doubles.jobs.create.assert_awaited_once_with(hashlib.sha256(OWNER.encode()).hexdigest())
    assert doubles.jobs.finish.await_args.kwargs["status"] == "COMPLETED"


@pytest.mark.asyncio
async def test_an_admin_account_is_refused_before_anything_is_touched() -> None:
    use_case, doubles = _use_case(admin=True)

    with pytest.raises(AdminAccountErasureError):
        await use_case.execute(object(), ACCOUNT_ID)

    assert doubles.calls == []
    doubles.jobs.create.assert_not_awaited()


@pytest.mark.asyncio
async def test_incomplete_memory_erasure_keeps_the_account_for_a_retry() -> None:
    use_case, doubles = _use_case(memory_status="retry_required")

    outcome = await use_case.execute(object(), ACCOUNT_ID)

    assert outcome["status"] == "retry_required"
    assert doubles.calls == ["export_ids", "memory"]
    assert doubles.jobs.finish.await_args.kwargs["status"] == "RETRY_REQUIRED"
    assert doubles.jobs.finish.await_args.kwargs["store_results"] == {"failed_store": "memory"}


@pytest.mark.asyncio
async def test_a_retry_finishes_what_the_failed_run_left() -> None:
    use_case, doubles = _use_case()
    doubles.vectors.delete_user_scoped_lore.side_effect = [RuntimeError("down"), None]

    first = await use_case.execute(object(), ACCOUNT_ID)
    doubles.records.erase_records.assert_not_awaited()
    second = await use_case.execute(object(), ACCOUNT_ID)

    assert (first["status"], second["status"]) == ("retry_required", "completed")
    assert first["stores"]["failed_store"] == "qdrant_lore"
    doubles.records.erase_records.assert_awaited_once()


@pytest.mark.asyncio
async def test_private_sources_are_disabled_before_their_owner_is_forgotten() -> None:
    session = AsyncMock()

    await SqlAlchemyAccountErasure(session).erase_records(ACCOUNT_ID, OWNER)

    writes = [call.args[0] for call in session.execute.await_args_list]
    tables = [statement.table.name for statement in writes]
    assert tables[-1] == "accounts"
    assert tables.index("chunk_state") < tables.index("lore_parents")
    disable = writes[tables.index("ingestion_sources")]
    values = disable.compile().params
    assert values["status"] == "disabled"
    # A non-approved source cannot carry approval metadata, or it would no longer load.
    assert values["approved_by"] is None and values["approved_at"] is None
    assert ERASED_SUBJECT not in values.values()


@pytest.mark.asyncio
async def test_private_lore_leaves_every_lore_collection_and_no_other() -> None:
    lore = ["character_lore__v1", "world_lore", "story_lore__v2", "lore_canon__3_0"]
    lore.append("lore_dialogue__3_0")
    names = [SimpleNamespace(name=name) for name in [*lore, "memories", "image_memories"]]
    client = SimpleNamespace(
        get_collections=AsyncMock(return_value=SimpleNamespace(collections=names)),
        delete=AsyncMock(),
    )
    service = QdrantService.__new__(QdrantService)
    service._client = client
    service._sparse_encoder = Mock()

    await service.delete_user_scoped_lore(OWNER)

    assert [call.kwargs["collection_name"] for call in client.delete.await_args_list] == lore
    selector = client.delete.await_args.kwargs["points_selector"]
    matched = {condition.key: condition.match.value for condition in selector.filter.must}
    assert matched == {"access_scope": "user", "access_subject_id": OWNER}


def _export_file(directory: Path, export_id: uuid.UUID, suffix: str = "") -> Path:
    path = directory / f"{export_id}.zip{suffix}"
    path.write_bytes(b"zip")
    return path


@pytest.mark.asyncio
async def test_export_files_are_removed_once_the_erasure_is_committed(tmp_path: Path) -> None:
    ready, unfinished, missing, other = (uuid.uuid4() for _ in range(4))
    files = [_export_file(tmp_path, ready), _export_file(tmp_path, unfinished, ".tmp")]
    kept = _export_file(tmp_path, other)
    use_case, doubles = _use_case(export_ids=[ready, unfinished, missing], export_dir=tmp_path)
    present_at_commit: list[bool] = []
    doubles.jobs.finish.side_effect = lambda *_, **__: present_at_commit.append(files[0].exists())

    outcome = await use_case.execute(object(), ACCOUNT_ID)

    assert outcome["status"] == "completed"
    assert present_at_commit == [True]
    assert not any(path.exists() for path in files) and kept.exists()


@pytest.mark.asyncio
async def test_export_files_go_even_when_a_later_step_must_be_retried(tmp_path: Path) -> None:
    export_id = uuid.uuid4()
    path = _export_file(tmp_path, export_id)
    use_case, doubles = _use_case(export_ids=[export_id], export_dir=tmp_path)
    doubles.vectors.delete_user_scoped_lore.side_effect = RuntimeError("down")

    outcome = await use_case.execute(object(), ACCOUNT_ID)

    # The job rows naming the files are already gone, so a retry could not find them.
    assert outcome["status"] == "retry_required" and not path.exists()


@pytest.mark.asyncio
async def test_a_file_that_cannot_be_removed_is_left_to_the_sweeper(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_case, _ = _use_case(export_ids=[uuid.uuid4()], export_dir=tmp_path)
    monkeypatch.setattr(Path, "unlink", Mock(side_effect=OSError("read-only")))

    outcome = await use_case.execute(object(), ACCOUNT_ID)

    assert outcome["status"] == "completed"


@pytest.mark.asyncio
async def test_export_ids_are_read_from_this_accounts_export_jobs() -> None:
    export_id = uuid.uuid4()
    session = AsyncMock()
    session.scalars.return_value = [export_id]

    found = await SqlAlchemyAccountErasure(session).export_ids(ACCOUNT_ID)

    assert found == [export_id]
    params = session.scalars.await_args.args[0].compile().params
    assert set(params.values()) == {ACCOUNT_ID, "data_export.v1"}
