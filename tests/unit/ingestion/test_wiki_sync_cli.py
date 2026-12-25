"""Command dispatch, flags, output and exit codes of the wiki_sync CLI."""

import json
from contextlib import asynccontextmanager
from dataclasses import dataclass
from types import SimpleNamespace

import pytest

from app.application.ingestion.wiki_sync import RunStatus, SyncReport
from app.domain.ingestion.knowledge import KnowledgeBase
from app.domain.ingestion.release_gates import REQUIRED_QUALITY
from app.infrastructure.ingestion import gates_config
from app.infrastructure.ingestion.gold.gold_store import FileGoldStore
from app.infrastructure.ingestion.wiki_sync_config import load_wiki_sync_config
from app.interface.cli import wiki_sync

FLAGS = {
    "plan": {"max_pages": None},
    "sync": {"max_pages": None, "release_mode": False},
    "clean": {},
    "assemble": {},
    "embed": {"version": None},
    "load": {"version": None, "replace": False},
    "structured": {},
    "images": {},
    "report": {"version": None, "previous": None, "eval": None},
    "gate": {"version": None, "previous": None},
    "status": {},
}


class Engine:
    def __init__(self) -> None:
        self.disposed = 0

    async def dispose(self) -> None:
        self.disposed += 1


@dataclass
class Report:
    pages: int = 2


@pytest.fixture
def engine(monkeypatch) -> Engine:
    fake = Engine()
    monkeypatch.setattr(wiki_sync, "engine", fake)
    return fake


def _returning(value):
    async def produce(*args, **kwargs):
        return value

    return produce


@pytest.mark.parametrize("command", FLAGS)
def test_every_command_keeps_its_flags_and_defaults(command) -> None:
    parsed = vars(wiki_sync._parser().parse_args([command]))

    assert parsed["command"] == command
    assert FLAGS[command].items() <= parsed.items()


@pytest.mark.parametrize(
    ("command", "producer"),
    [
        ("status", "_status"),
        ("report", "_report"),
        ("embed", "_vectors"),
        ("load", "_vectors"),
        ("assemble", "_assemble"),
        ("clean", "_clean"),
        ("structured", "_structured"),
    ],
)
def test_command_prints_its_result_and_disposes_the_engine(
    command, producer, engine, monkeypatch, capsys
) -> None:
    monkeypatch.setattr(wiki_sync, producer, _returning({"title": "千咲"}))

    assert wiki_sync.main([command]) == 0
    assert capsys.readouterr().out == '{\n "title": "千咲"\n}\n'
    assert engine.disposed == 1


@pytest.mark.parametrize(("command", "producer"), [("gate", "_data_gate"), ("images", "_images")])
@pytest.mark.parametrize(("passed", "code"), [(True, 0), (False, 1)])
def test_gated_command_exit_code(command, producer, passed, code, engine, monkeypatch) -> None:
    verdict = SimpleNamespace(passed=passed)
    fake = (lambda args: verdict) if command == "gate" else _returning(verdict)
    monkeypatch.setattr(wiki_sync, producer, fake)

    assert wiki_sync.main([command]) == code
    assert engine.disposed == 1


@pytest.mark.parametrize(
    ("argv", "called", "status", "code"),
    [
        (["plan"], ("plan", False, None), RunStatus.PLANNED, 0),
        (["sync", "--release-mode", "--max-pages", "5"], ("sync", True, 5), RunStatus.SUCCEEDED, 0),
        (["sync"], ("sync", False, None), RunStatus.FAILED, 1),
    ],
)
def test_fetch_commands(argv, called, status, code, engine, monkeypatch, capsys) -> None:
    calls = []

    @asynccontextmanager
    async def service(config, *, release_mode, max_pages):
        async def run(name):
            calls.append((name, release_mode, max_pages))
            return SyncReport(run_id=0, status=status, stats={}, decisions=(), failures=())

        yield SimpleNamespace(plan=lambda: run("plan"), sync=lambda: run("sync"))

    monkeypatch.setattr(wiki_sync, "_service", service)

    assert wiki_sync.main(argv) == code
    assert calls == [called]
    assert json.loads(capsys.readouterr().out)["run_id"] is None
    assert engine.disposed == 1


def test_engine_is_disposed_when_a_command_fails(engine, monkeypatch) -> None:
    async def fail():
        raise RuntimeError("boom")

    monkeypatch.setattr(wiki_sync, "_status", fail)

    with pytest.raises(RuntimeError, match="boom"):
        wiki_sync.main(["status"])
    assert engine.disposed == 1


async def test_wiki_client_is_configured_from_the_source(monkeypatch) -> None:
    clients = []

    class Stage:
        def __init__(self, *args) -> None:
            pass

        async def run(self) -> Report:
            return Report()

    monkeypatch.setattr(wiki_sync, "StructuredStage", Stage)
    monkeypatch.setattr(wiki_sync, "MediaWikiClient", lambda client, source: clients.append(client))
    source = load_wiki_sync_config().source

    assert await wiki_sync._structured(SimpleNamespace(source=source)) == {"pages": 2}

    [client] = clients
    assert client.headers["User-Agent"] == source.user_agent
    assert client.timeout.read == source.timeout_seconds
    assert client.follow_redirects and client.max_redirects == wiki_sync.MAX_REDIRECTS
    assert client.is_closed


def test_data_gate_does_not_depend_on_the_retrieval_policy(tmp_path, monkeypatch) -> None:
    quality = dict.fromkeys(REQUIRED_QUALITY, 0) | {"chunks": 1, "pages": 1}
    manifest = {"quality": quality, "counts": {"collection": {"lore_canon": 1}}}
    empty = KnowledgeBase((), (), (), (), ())
    FileGoldStore(tmp_path).write("2026.11.02-1", [], {}, empty, manifest)
    monkeypatch.setattr(wiki_sync, "_data_root", lambda: tmp_path)
    monkeypatch.setattr(gates_config.yaml, "safe_load", lambda _: {"data": {}})

    assert wiki_sync._data_gate(SimpleNamespace(version=None, previous=None)).passed
