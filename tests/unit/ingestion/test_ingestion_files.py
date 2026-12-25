"""On-disk contract of the file stores: names, payload bytes and atomic replacement (ING-007)."""

import gzip
import json
import os
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.domain.ingestion.documents import CanonicalDocument
from app.domain.ingestion.entity_images import ImageRecord
from app.domain.ingestion.knowledge import StructuredPage
from app.domain.interfaces.wiki_ingestion import ParsedPage
from app.infrastructure.ingestion.bronze_store import FileBronzeStore
from app.infrastructure.ingestion.entity_image_store import FileImageVault
from app.infrastructure.ingestion.gold.structured_store import FileStructuredStore
from app.infrastructure.ingestion.gold.vector_cache import FileVectorCache
from app.infrastructure.ingestion.silver.silver_store import FileSilverStore, document_to_dict

PAGE = ParsedPage(
    page_id=7,
    title="Chisa — 千咲",
    revid=99,
    html="<p>Chisa</p>",
    categories=("Resonators",),
    templates=(),
    sections=(),
    properties={},
    url="https://wiki.test/wiki/Chisa",
    license="CC BY-SA",
    fetched_at=datetime(2026, 11, 1, tzinfo=UTC),
)
DOCUMENT = CanonicalDocument(
    page_id=7,
    title="Chisa — 千咲",
    revid=3,
    family="resonator",
    cleaner_version="silver-1",
    url="https://wiki.test/wiki/Chisa",
    license="CC BY-SA",
    blocks=(),
    infoboxes=(),
    glossary=(),
    links=(),
    removed={},
)


@pytest.fixture
def replaced(monkeypatch, tmp_path) -> list[tuple[str, str]]:
    """Every (temporary, target) rename, relative to the store root."""
    moves: list[tuple[str, str]] = []
    real = os.replace

    def spy(source, target) -> None:
        moves.append(tuple(Path(p).relative_to(tmp_path).as_posix() for p in (source, target)))
        real(source, target)

    monkeypatch.setattr(os, "replace", spy)
    return moves


def _json_bytes(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False).encode("utf-8")


def test_bronze_bytes_and_temporary_name(tmp_path, replaced) -> None:
    key = FileBronzeStore(tmp_path).save(PAGE)

    record = {"schema_version": 1, **asdict(PAGE), "fetched_at": PAGE.fetched_at.isoformat()}
    assert gzip.decompress((tmp_path / key).read_bytes()) == _json_bytes(record)
    assert replaced == [(key.removesuffix(".gz") + ".tmp", key)]


def test_silver_bytes_and_temporary_name(tmp_path, replaced) -> None:
    path = FileSilverStore(tmp_path).save("k1", DOCUMENT)

    payload = gzip.decompress((tmp_path / path).read_bytes())
    assert payload == _json_bytes(document_to_dict(DOCUMENT))
    assert replaced == [("silver/7/k1.json.tmp", "silver/7/k1.json.gz")]


def test_structured_bytes_and_temporary_name(tmp_path, replaced) -> None:
    FileStructuredStore(tmp_path).save({2: StructuredPage(12, ({"name": "千咲"},), ("Old",))})

    stored = (tmp_path / "structured/infoboxes.json.gz").read_bytes()
    record = {"2": {"revid": 12, "infoboxes": [{"name": "千咲"}], "redirects": ["Old"]}}
    assert gzip.decompress(stored) == _json_bytes(record)
    assert replaced == [("structured/infoboxes.json.tmp", "structured/infoboxes.json.gz")]


def test_vector_shard_name_and_content(tmp_path, replaced) -> None:
    cache = FileVectorCache(tmp_path, "org/model")

    cache.save({"a": [1.0, 2.0]})

    [(temporary, target)] = replaced
    assert target.startswith("vectors/org_model/") and target.endswith(".npz")
    assert temporary == target.removesuffix(".npz") + ".tmp"
    assert cache.load(["a"]) == {"a": [1.0, 2.0]}


def test_image_vault_appends_the_temporary_suffix(tmp_path, replaced) -> None:
    vault = FileImageVault(tmp_path)

    original, display = vault.save("ab" * 32, "image/png", b"original", b"display")
    vault.save_index([])

    assert replaced == [
        (f"{original}.tmp", original),
        (f"{display}.tmp", display),
        ("images/index.json.tmp", "images/index.json"),
    ]
    assert (tmp_path / original).read_bytes() == b"original"
    assert (tmp_path / display).read_bytes() == b"display"
    assert (tmp_path / "images/index.json").read_bytes() == b"[]"


def test_image_index_text(tmp_path) -> None:
    record = ImageRecord(**_image_record_fields())

    FileImageVault(tmp_path).save_index([record])

    expected = json.dumps([asdict(record)], ensure_ascii=False, indent=1).encode("utf-8")
    assert (tmp_path / "images/index.json").read_bytes() == expected


def _image_record_fields() -> dict[str, object]:
    from dataclasses import MISSING, fields

    values = {"name": "千咲.png", "entities": ("Chisa",)}
    return {
        f.name: values.get(f.name, "x")
        for f in fields(ImageRecord)
        if f.name in values or (f.default is MISSING and f.default_factory is MISSING)
    }


def test_failed_rename_keeps_the_previous_file(tmp_path, monkeypatch) -> None:
    store = FileStructuredStore(tmp_path)
    store.save({1: StructuredPage(1, ())})

    def fail(source, target) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(OSError, match="disk full"):
        store.save({2: StructuredPage(2, ())})

    assert set(store.load()) == {1}
