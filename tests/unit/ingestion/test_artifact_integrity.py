"""Stored artifacts are trusted only when their checksum and schema version still match."""

import gzip
import json
from datetime import UTC, datetime

import pytest

from app.domain.ingestion.documents import CanonicalDocument
from app.domain.ingestion.knowledge import KnowledgeBase
from app.domain.interfaces.wiki_ingestion import ParsedPage
from app.infrastructure.ingestion.bronze_store import FileBronzeStore
from app.infrastructure.ingestion.gold.gold_store import FileGoldStore
from app.infrastructure.ingestion.silver.silver_store import FileSilverStore

VERSION = "2026.11.02-1"
EMPTY = KnowledgeBase((), (), (), (), ())


def _gold(tmp_path) -> FileGoldStore:
    store = FileGoldStore(tmp_path)
    store.write(VERSION, [], {}, EMPTY, {})
    return store


def _rewrite_manifest(tmp_path, **changes) -> None:
    path = tmp_path / "gold" / VERSION / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8")) | changes
    path.write_text(json.dumps(manifest), encoding="utf-8")


@pytest.mark.parametrize(
    ("name", "read"),
    [("chunks.jsonl.gz", "read_chunks"), ("knowledge.json.gz", "read_knowledge")],
)
def test_altered_gold_file_is_not_served(tmp_path, name, read) -> None:
    store = _gold(tmp_path)
    altered = {"entities": [], "aliases": [], "glossary": [], "quests": [], "locations": []}
    payload = b"" if read == "read_chunks" else json.dumps(altered).encode("utf-8")
    (tmp_path / "gold" / VERSION / name).write_bytes(gzip.compress(payload, mtime=1))

    with pytest.raises(ValueError, match="checksum"):
        getattr(store, read)(VERSION)


@pytest.mark.parametrize("read", ["read_chunks", "read_knowledge"])
def test_gold_without_a_recorded_checksum_is_not_served(tmp_path, read) -> None:
    store = _gold(tmp_path)
    _rewrite_manifest(tmp_path, checksums={})

    with pytest.raises(ValueError, match="checksum"):
        getattr(store, read)(VERSION)


def _rewrite_record(path, version) -> None:
    """`version=None` drops the field, as an artifact of unknown origin would."""
    record = json.loads(gzip.decompress(path.read_bytes()))
    record.pop("schema_version")
    if version is not None:
        record["schema_version"] = version
    path.write_bytes(gzip.compress(json.dumps(record).encode("utf-8")))


@pytest.mark.parametrize("version", [2, None])
def test_bronze_page_of_an_unknown_schema_is_refused(tmp_path, version) -> None:
    fetched = datetime(2026, 11, 1, tzinfo=UTC)
    page = ParsedPage(7, "P", 1, "<p/>", (), (), (), {}, "u", "l", fetched)
    store = FileBronzeStore(tmp_path)
    key = store.save(page)
    _rewrite_record(tmp_path / key, version)

    with pytest.raises(ValueError, match="schema_version"):
        store.load(key)


@pytest.mark.parametrize("version", [2, None])
def test_silver_document_of_an_unknown_schema_is_refused(tmp_path, version) -> None:
    store = FileSilverStore(tmp_path)
    path = store.save("k1", CanonicalDocument(7, "P", 1, "lore", "v", ()))
    _rewrite_record(tmp_path / path, version)

    with pytest.raises(ValueError, match="schema_version"):
        store.load(path)


def test_gold_manifest_records_its_schema_version(tmp_path) -> None:
    assert _gold(tmp_path).read_manifest(VERSION)["schema_version"] == 1


@pytest.mark.parametrize("read", ["read_manifest", "read_chunks", "read_knowledge"])
def test_gold_of_an_unknown_schema_is_refused(tmp_path, read) -> None:
    store = _gold(tmp_path)
    _rewrite_manifest(tmp_path, schema_version=2)

    with pytest.raises(ValueError, match="schema_version"):
        getattr(store, read)(VERSION)


def test_gold_published_before_the_field_existed_is_still_read(tmp_path) -> None:
    store = _gold(tmp_path)
    path = tmp_path / "gold" / VERSION / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest.pop("schema_version", None)
    path.write_text(json.dumps(manifest), encoding="utf-8")

    assert store.read_chunks(VERSION) == []
