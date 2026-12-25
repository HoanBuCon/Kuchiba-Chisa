"""Fail-closed corpus safety for a cleaned page over the shared guards (SEC-RAG-001)."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from dataclasses import replace
from hashlib import sha256
from typing import Any

from app.domain.ingestion.documents import Block, CanonicalDocument, GlossaryEntry
from app.domain.ingestion.pages import PageState
from app.domain.models.corpus_safety_exception import ApprovedPageSafetyException
from app.domain.services.guardrails import CorpusSafetyGate
from app.domain.services.guardrails.pii_redaction import PiiRedactor

EMAIL_ONLY = {"email"}


def _strings(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list | tuple):
        for item in value:
            yield from _strings(item)


def _map_strings(value: Any, transform: Callable[[str], str]) -> Any:
    if isinstance(value, str):
        return transform(value)
    if isinstance(value, dict):
        return {key: _map_strings(item, transform) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return type(value)(_map_strings(item, transform) for item in value)
    return value


def _corpus_texts(document: CanonicalDocument) -> Iterator[str]:
    # Dialogue turns are rendered into block.text, so they need no separate pass.
    yield document.title
    for block in document.blocks:
        yield block.text
        if block.title:
            yield block.title
    for entry in document.glossary:
        yield entry.definition
    yield from _strings(document.infoboxes)


def document_source_texts(document: CanonicalDocument) -> tuple[str, ...]:
    """The pieces an owner approval can name."""
    return tuple(_corpus_texts(document))


def document_name_texts(document: CanonicalDocument) -> Iterator[str]:
    """Page strings that reach the knowledge tables without passing through a chunk."""
    yield document.title
    for entry in document.glossary:
        yield entry.term
    for _, name in document.other_names:
        yield name
    for box in document.infoboxes:
        yield from box
        yield from _strings(box)


def state_name_texts(state: PageState) -> tuple[str, ...]:
    return (state.title, *state.redirects, *state.aliases, *state.categories)


def infobox_texts(infoboxes: tuple[dict[str, str], ...]) -> Iterator[str]:
    for box in infoboxes:
        yield from box
        yield from _strings(box)


def _collapsed(text: str) -> str:
    return " ".join(text.split())


class CorpusSafetyPolicy:
    def __init__(
        self,
        gate: CorpusSafetyGate | None = None,
        pii: PiiRedactor | None = None,
        exceptions: Iterable[ApprovedPageSafetyException] = (),
    ) -> None:
        self._gate = gate or CorpusSafetyGate()
        self._pii = pii or PiiRedactor()
        self._exempt = {(e.page_id, e.rule_id, e.content_sha256) for e in exceptions}

    @property
    def version(self) -> str:
        """Rules and approvals together: changing either makes earlier verdicts stale."""
        source = repr(
            (self._gate.ruleset_version, self._pii.ruleset_version, sorted(self._exempt))
        )
        return sha256(source.encode("utf-8")).hexdigest()[:16]

    def stored_findings(
        self, page_id: int, sources: Iterable[str], stored: Iterable[str]
    ) -> tuple[str, ...]:
        """Rules broken by stored text, where only wording inside an approved piece is excused."""
        approved = self._approved_matches(page_id, sources)
        findings: set[str] = set()
        for text in stored:
            findings.update(
                rule
                for rule, match in self._gate.findings(text)
                if not any(_collapsed(match) in wording for wording in approved.get(rule, ()))
            )
            findings.update(f"pii:{name}" for name in self._pii.redact(text).categories)
        return tuple(sorted(findings))

    def _approved_matches(self, page_id: int, sources: Iterable[str]) -> dict[str, list[str]]:
        approved: dict[str, list[str]] = {}
        for piece in sources:
            checksum = sha256(piece.encode("utf-8")).hexdigest()
            for rule, match in self._gate.findings(piece):
                if (page_id, rule, checksum) in self._exempt:
                    approved.setdefault(rule, []).append(_collapsed(match))
        return approved

    def redact_emails(self, document: CanonicalDocument) -> CanonicalDocument:
        """Mask addresses, which carry no lore; a text with other PII stays intact to be blocked."""
        return replace(
            document,
            blocks=tuple(self._redact_block(block) for block in document.blocks),
            glossary=tuple(
                GlossaryEntry(entry.term, self._without_email(entry.definition))
                for entry in document.glossary
            ),
            infoboxes=_map_strings(document.infoboxes, self._without_email),
        )

    def scan(self, document: CanonicalDocument) -> tuple[str, ...]:
        """Return every rule the page breaks; any finding not exempted quarantines it."""
        findings: set[str] = set()
        for text in _corpus_texts(document):
            rule = self._rule(text, document.page_id)
            if rule:
                findings.add(rule)
            findings.update(f"pii:{name}" for name in self._pii.redact(text).categories)
        return tuple(sorted(findings))

    def vet_infoboxes(
        self, page_id: int, infoboxes: tuple[dict[str, str], ...]
    ) -> tuple[tuple[dict[str, str], ...], tuple[str, ...]]:
        """Masked infobox data and its findings, for pages that skip the silver stage."""
        masked = _map_strings(infoboxes, self._without_email)
        findings: set[str] = set()
        for text in _strings(masked):
            rule = self._rule(text, page_id)
            if rule:
                findings.add(rule)
            findings.update(f"pii:{name}" for name in self._pii.redact(text).categories)
        return masked, tuple(sorted(findings))

    def _redact_block(self, block: Block) -> Block:
        return replace(
            block,
            text=self._without_email(block.text),
            turns=tuple(replace(turn, text=self._without_email(turn.text)) for turn in block.turns),
        )

    def _without_email(self, text: str) -> str:
        result = self._pii.redact(text)
        return result.value if set(result.categories) == EMAIL_ONLY else text

    def _rule(self, text: str, page_id: int) -> str | None:
        checksum = sha256(text.encode("utf-8")).hexdigest()
        decision = self._gate.inspect(text=text, source_id=f"page:{page_id}", checksum=checksum)
        if not decision.quarantined or (page_id, decision.rule_id, checksum) in self._exempt:
            return None
        return decision.rule_id
