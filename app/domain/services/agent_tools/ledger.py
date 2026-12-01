"""Append-only evidence ledger: the only path from tools to the Composer (AGT-004, STD-AI-008)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from app.domain.models.evidence import Evidence, EvidenceAccess


@dataclass(frozen=True)
class LedgerEntry:
    evidence: Evidence
    tool: str
    step: int

    @property
    def evidence_id(self) -> str:
        return self.evidence.evidence_id

    @property
    def source(self) -> str:
        return self.evidence.provenance.source_id

    @property
    def access(self) -> EvidenceAccess:
        return self.evidence.access

    @property
    def corpus_version(self) -> str | None:
        return self.evidence.provenance.source_version


class EvidenceLedger:
    """Entries are never edited or removed; the first record of an evidence ID wins."""

    def __init__(self) -> None:
        self._entries: dict[str, LedgerEntry] = {}

    def record(self, tool: str, step: int, evidence: Iterable[Evidence]) -> tuple[LedgerEntry, ...]:
        added: list[LedgerEntry] = []
        for item in evidence:
            if item.evidence_id in self._entries:
                continue
            entry = LedgerEntry(item, tool, step)
            self._entries[item.evidence_id] = entry
            added.append(entry)
        return tuple(added)

    def is_citable(self, evidence_id: str) -> bool:
        return evidence_id in self._entries

    def get(self, evidence_id: str) -> LedgerEntry | None:
        return self._entries.get(evidence_id)

    def entries(self) -> tuple[LedgerEntry, ...]:
        return tuple(self._entries.values())
