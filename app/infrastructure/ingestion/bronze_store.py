"""Immutable bronze store: one gzip JSON per (page_id, revid, render hash), relative keys."""

from __future__ import annotations

import gzip
import hashlib
import json
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from app.domain.interfaces.wiki_ingestion import ParsedPage
from app.infrastructure.ingestion.files import atomic_write_bytes, require_schema_version

SCHEMA_VERSION = 1


def render_hash(html: str) -> str:
    return hashlib.sha256(html.encode("utf-8")).hexdigest()


class FileBronzeStore:
    """Keys are relative to the store root so artifacts move between machines (ING-007)."""

    def __init__(self, root: Path) -> None:
        self._root = root

    def save(self, page: ParsedPage) -> str:
        key = f"bronze/{page.page_id}/{page.revid}-{render_hash(page.html)[:16]}.json.gz"
        target = self._root / key
        if target.exists():
            return key
        record = {
            "schema_version": SCHEMA_VERSION,
            **asdict(page),
            "fetched_at": page.fetched_at.isoformat(),
        }
        payload = json.dumps(record, ensure_ascii=False).encode("utf-8")
        atomic_write_bytes(target, gzip.compress(payload))
        return key

    def load(self, key: str) -> ParsedPage:
        path = (self._root / key).resolve()
        if not path.is_relative_to(self._root.resolve()):
            raise ValueError("bronze key escapes the store root")
        record = json.loads(gzip.decompress(path.read_bytes()))
        require_schema_version(record.pop("schema_version", None), SCHEMA_VERSION, key)
        return ParsedPage(
            **{
                **record,
                "categories": tuple(record["categories"]),
                "templates": tuple(record["templates"]),
                "sections": tuple(record["sections"]),
                "fetched_at": datetime.fromisoformat(record["fetched_at"]),
            }
        )
