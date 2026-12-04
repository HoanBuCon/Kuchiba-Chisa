"""Weekly reflection: fold a week of relationship events into core memory milestones (MEM-010).

It reuses the consolidation merge, so it only adds or retires milestones it wrote itself and the
profile never grows past the core memory limits (MEM-001, MEM-006).
"""

from __future__ import annotations

from typing import Any

from app.domain.interfaces.core_memory_consolidation import ICoreMemoryConsolidationStore
from app.domain.interfaces.llm_provider import BaseLLMAdapter, LLMPurpose, StructuredPrompt
from app.domain.interfaces.memory_reflection import IReflectionInputSource, ReflectionInputs
from app.domain.services.core_memory import MAX_ITEM_CHARS, CoreMemory
from app.domain.services.core_memory_consolidator import Proposal, apply_proposal
from app.domain.services.guardrails.pii_redaction import PiiRedactor
from app.shared.utils.logger import get_logger

log = get_logger(__name__)

MILESTONES = "milestones"
REFLECTION_WINDOW_SECONDS = 7 * 24 * 3_600
REFLECTION_TEMPERATURE = 0.2

_STRING_ARRAY = {"type": "array", "items": {"type": "string"}}
RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"add": _STRING_ARRAY, "retire": _STRING_ARRAY},
    "required": ["add", "retire"],
}

SYSTEM_PROMPT = (
    "You review one week of an AI companion's (Kuchiba Chisa) relationship with one person.\n"
    "You get the current relationship milestones, split into entries written by the person "
    "(read-only) and entries you wrote earlier, plus what happened this week.\n"
    'Return JSON: {"add": [str], "retire": [str]}.\n'
    "- add: lasting turning points of the relationship (a shared event, a trust or mood shift, "
    f"a promise kept), one short sentence each, at most {MAX_ITEM_CHARS} characters, in the "
    "language of the notes. Skip anything already covered or only said in passing.\n"
    "- retire: copy an entry you wrote earlier EXACTLY when this week made it outdated or false. "
    "Never retire entries written by the person.\n"
    "Prefer returning nothing over guessing. Never invent events."
)


class MemoryReflector:
    def __init__(
        self,
        llm: BaseLLMAdapter,
        store: ICoreMemoryConsolidationStore,
        source: IReflectionInputSource,
        pii_redactor: PiiRedactor | None = None,
    ) -> None:
        self._llm = llm
        self._store = store
        self._source = source
        self._redactor = pii_redactor or PiiRedactor()

    async def reflect(self, owner: str, since: int) -> bool:
        """False when the person edited their core memory meanwhile; the next week retries."""
        inputs = await self._source.load(owner, since)
        if inputs.is_empty:
            return True
        state = await self._store.load(owner)
        current = CoreMemory.model_validate(state.content)
        owned = state.job_owned.get(MILESTONES, [])
        proposal = await self._propose(current, owned, inputs)
        updated, job_owned = apply_proposal(current, state.job_owned, proposal, self._redactor)
        changed = updated != current
        stored = await self._store.commit(
            owner,
            expected_version=state.version,
            content=updated.model_dump() if changed else None,
            job_owned=job_owned,
            # The consolidation watermark is not this job's to move.
            consolidated_through=state.consolidated_through,
            boundary_ids=state.boundary_ids,
        )
        log.info("Memory reflection finished", changed=changed, stored=stored)
        return stored

    async def _propose(
        self, current: CoreMemory, owned: list[str], inputs: ReflectionInputs
    ) -> Proposal:
        prompt = StructuredPrompt(
            system=SYSTEM_PROMPT,
            history=[],
            user_message=self._redactor.redact(_describe(current, owned, inputs)).value,
            response_schema=RESPONSE_SCHEMA,
            temperature=REFLECTION_TEMPERATURE,
            purpose=LLMPurpose.MEMORY_RECONCILIATION,
        )
        response = await self._llm.generate(prompt)
        return _parse(response.parsed)


def _describe(current: CoreMemory, owned: list[str], inputs: ReflectionInputs) -> str:
    lines = [
        f"Milestones written by the person: {[m for m in current.milestones if m not in owned]}",
        f"Milestones you wrote earlier: {[m for m in current.milestones if m in owned]}",
    ]
    for label, items in (
        ("New memories", inputs.memories),
        ("New facts", inputs.facts),
        ("Conversation summaries", inputs.thread_summaries),
    ):
        if items:
            lines.append(f"{label}:")
            lines += [f"- {item}" for item in items]
    return "\n".join(lines)


def _parse(parsed: Any) -> Proposal:
    if not isinstance(parsed, dict):
        return Proposal()
    return Proposal(
        add={MILESTONES: _strings(parsed.get("add"))},
        retire={MILESTONES: _strings(parsed.get("retire"))},
    )


def _strings(value: Any) -> list[str]:
    return [item for item in value if isinstance(item, str)] if isinstance(value, list) else []
