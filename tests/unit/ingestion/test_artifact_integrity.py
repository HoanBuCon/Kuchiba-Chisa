"""Stored artifacts are trusted only when their checksum and schema version still match."""

import gzip
import json

import pytest

from app.domain.ingestion.knowledge import KnowledgeBase
from app.infrastructure.ingestion.gold.gold_store import FileGoldStore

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
