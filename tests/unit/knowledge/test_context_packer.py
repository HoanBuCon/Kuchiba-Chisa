"""Context Packer: budgets, compression, trust order, memories, span counts (ADV-006, ADV-011)."""

from __future__ import annotations

from dataclasses import replace
from uuid import uuid4

import pytest

from app.application.chat_turns import TurnRequest
from app.domain.models.evidence import (
    Evidence,
    EvidenceAccess,
    EvidenceProvenance,
    EvidenceScore,
)
from app.domain.services.knowledge.context_packer import (
    ContextPacker,
    PackerSettings,
    PackInput,
    PackSection,
    SectionBudgets,
    edges_first,
    truncate_to_tokens,
)
from tests.support.fakes import turn_service
from tests.support.otel_capture import OtelCapture
from tests.unit.test_chat_turns import EVIDENCE, Composer, Flow, Threads

WORDS = ("kiếm", "rồng", "biển", "lửa", "gió")


def count(text: str) -> int:
    return len(text.split())


class KeywordEmbedder:
    """One dimension per keyword, so similarity is exactly shared vocabulary."""

    model_name = "keyword"
    dimension = len(WORDS)
    version = "1"

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.calls = 0

    async def embed_text(self, text: str, prefix: str = "query: ") -> list[float]:
        return (await self.embed_batch([text], prefix))[0]

    async def embed_batch(self, texts: list[str], prefix: str = "query: ") -> list[list[float]]:
        self.calls += 1
        if self.fail:
            raise RuntimeError("provider down")
        return [[float(text.lower().count(word)) for word in WORDS] for text in texts]


class Parents:
    def __init__(self, texts: dict[str, str]) -> None:
        self._texts = texts

    async def texts(self, parent_ids):
        return {pid: self._texts[pid] for pid in parent_ids if pid in self._texts}


def lore(
    evidence_id: str,
    text: str,
    *,
    score: float = 1.0,
    source_type: str = "canon",
    collection: str = "lore_canon",
    kind: str = "lore",
    **provenance,
) -> Evidence:
    return Evidence(
        evidence_id=evidence_id,
        kind=kind,
        text=text,
        provenance=EvidenceProvenance(
            source_id=f"src-{evidence_id}",
            source_title=f"Title {evidence_id}",
            source_type=source_type,
            collection=collection,
            **provenance,
        ),
        access=EvidenceAccess(scope="public"),
        score=EvidenceScore(final=score),
    )


def packer(budgets: SectionBudgets | None = None, **kwargs) -> ContextPacker:
    settings = PackerSettings(
        budgets=budgets or SectionBudgets(),
        parent_expansion=kwargs.pop("parent_expansion", False),
        min_item_tokens=kwargs.pop("min_item_tokens", 5),
    )
    return ContextPacker(settings, count_tokens=count, **kwargs)


def words(n: int, word: str = "lorem") -> str:
    return " ".join([word] * n)


async def test_no_section_exceeds_its_budget() -> None:
    budgets = SectionBudgets(
        canon=60,
        structured=30,
        dialogue=30,
        web=25,
        history=40,
        summary=15,
        memories=20,
        untrusted=20,
    )
    evidence = [lore(f"c{i}", f"Câu số {i} về kiếm. " * 12, score=1 - i / 10) for i in range(5)] + [
        lore("s", words(80), collection="kb_entity"),
        lore("d", words(80), source_type="dialogue", collection="lore_dialogue"),
    ]
    data = PackInput(
        question="kiếm",
        evidence=evidence,
        history=[
            {"role": "user", "content": words(30)},
            {"role": "assistant", "content": words(30)},
        ],
        memories=[words(15), words(15)],
        summary=words(100),
        web=[words(20), words(20)],
        attachments=[words(15)],
        reference=words(15),
    )

    packed = await packer(budgets, embedder=KeywordEmbedder()).pack(data)

    for section in PackSection:
        assert packed.tokens[section] <= budgets.of(section), section
    for item in packed.evidence:
        assert item.evidence_id


async def test_everything_that_fits_is_kept_untouched() -> None:
    item = lore("a", "Một câu ngắn.")

    packed = await packer().pack(PackInput(question="q", evidence=[item], summary="Tóm tắt."))

    assert packed.evidence[0].text.endswith("\nMột câu ngắn.")
    assert packed.summary == "Tóm tắt."


async def test_compression_keeps_the_sentences_closest_to_the_question() -> None:
    text = (
        "Lửa cháy rực ở phía nam. Rồng bay qua biển lớn. "
        "Gió thổi nhẹ trên đồi. Kiếm của hiệp sĩ rất sắc. Biển xanh vô tận."
    )
    budgets = SectionBudgets(canon=20)

    packed = await packer(budgets, embedder=KeywordEmbedder()).pack(
        PackInput(question="kiếm rồng", evidence=[lore("a", text)])
    )

    body = packed.evidence[0].text.split("\n", 1)[1]
    assert "Kiếm của hiệp sĩ" in body
    assert "Rồng bay" in body
    assert "Gió thổi" not in body
    assert packed.tokens[PackSection.CANON] <= 20


async def test_compression_without_embeddings_still_respects_the_budget() -> None:
    embedder = KeywordEmbedder(fail=True)

    packed = await packer(SectionBudgets(canon=15), embedder=embedder).pack(
        PackInput(question="kiếm", evidence=[lore("a", words(100))])
    )

    assert packed.tokens[PackSection.CANON] <= 15
    assert "packer_embedding_failed" in packed.degraded


async def test_trust_order_puts_canon_at_the_edge_and_dialogue_in_the_middle() -> None:
    evidence = [
        lore("d", "lời thoại", source_type="dialogue", collection="lore_dialogue"),
        lore("s", "thẻ", collection="kb_entity"),
        lore("c", "canon"),
    ]

    packed = await packer().pack(PackInput(question="q", evidence=evidence))

    ids = [item.evidence_id for item in packed.evidence]
    assert ids == ["c", "d", "s"]
    assert packed.evidence[0].text.startswith("[canon: ")
    assert packed.evidence[1].text.startswith("[dialogue: ")
    assert packed.evidence[2].text.startswith("[structured: ")


def test_edges_first_keeps_the_two_best_at_the_ends() -> None:
    assert edges_first(list("abcde")) == tuple("acedb")


async def test_memories_are_never_evidence() -> None:
    evidence = [
        lore("m1", "trí nhớ", kind="memory"),
        lore("g1", "trí nhớ guild", kind="guild_memory"),
        lore("i1", "ảnh", kind="image_memory"),
        lore("w1", "web", kind="web"),
        lore("c", "canon"),
    ]

    packed = await packer().pack(
        PackInput(question="q", evidence=evidence, memories=["Người dùng thích kiếm."])
    )

    assert [item.evidence_id for item in packed.evidence] == ["c"]
    assert packed.memories == ("Người dùng thích kiếm.",)
    assert all("[" not in memory for memory in packed.memories)


async def test_chunks_of_one_parent_merge_in_chunk_order() -> None:
    parent = {"parent_id": "p1"}
    evidence = [
        lore("b", "Đoạn hai.", score=0.5, chunk_index=1, **parent),
        lore("a", "Đoạn một.", score=0.9, chunk_index=0, **parent),
        lore("z", "Khác."),
    ]

    packed = await packer().pack(PackInput(question="q", evidence=evidence))

    merged = next(item for item in packed.evidence if item.evidence_id == "a")
    assert merged.text.endswith("Đoạn một.\nĐoạn hai.")
    assert len(packed.evidence) == 2


async def test_parent_expansion_is_bounded_and_gated_by_its_flag() -> None:
    chunk = "Rồng ngủ dưới biển."
    parent_text = f"Mở đầu dài. {chunk} " + words(200)
    item = lore("a", chunk, parent_id="p1")
    parents = Parents({"p1": parent_text})
    data = PackInput(question="rồng", evidence=[item])

    off = await packer(parents=parents).pack(data)
    on = await ContextPacker(
        PackerSettings(parent_expansion=True, max_parent_tokens=30, min_item_tokens=5),
        parents=parents,
        count_tokens=count,
    ).pack(data)

    assert off.evidence[0].text.endswith(chunk)
    assert "Mở đầu dài." in on.evidence[0].text
    assert count(on.evidence[0].text) <= 36


async def test_a_failing_parent_source_keeps_the_chunk() -> None:
    class Broken:
        async def texts(self, parent_ids):
            raise RuntimeError("db")

    packed = await packer(parent_expansion=True, parents=Broken()).pack(
        PackInput(question="q", evidence=[lore("a", "Đoạn.", parent_id="p1")])
    )

    assert packed.evidence[0].text.endswith("Đoạn.")
    assert "parent_expansion_failed" in packed.degraded


async def test_each_sub_query_claims_its_best_passage_first() -> None:
    evidence = [
        lore("fire1", "lửa lửa lửa " + words(30), score=0.9),
        lore("fire2", "lửa lửa " + words(30), score=0.8),
        lore("sea", "biển biển " + words(30), score=0.1),
    ]

    packed = await packer(SectionBudgets(canon=50), embedder=KeywordEmbedder()).pack(
        PackInput(question="lửa và biển", evidence=evidence, sub_queries=("lửa", "biển"))
    )

    assert {"fire1", "sea"} <= {item.evidence_id for item in packed.evidence}


async def test_history_keeps_the_newest_turns_starting_on_a_user_message() -> None:
    history = [
        {"role": "user", "content": words(10)},
        {"role": "assistant", "content": words(10)},
        {"role": "user", "content": "câu mới"},
        {"role": "assistant", "content": "trả lời mới"},
    ]

    packed = await packer(SectionBudgets(history=15)).pack(
        PackInput(question="q", evidence=[], history=history)
    )

    assert [m["content"] for m in packed.history] == ["câu mới", "trả lời mới"]


def test_truncate_to_tokens_respects_the_limit() -> None:
    cut = truncate_to_tokens(words(50), 10, count)

    assert count(cut) <= 10
    assert truncate_to_tokens("ngắn", 10, count) == "ngắn"
    assert truncate_to_tokens("x", 0, count) == ""


def _service(composer, packer_: ContextPacker | None, telemetry=None):
    return turn_service(Threads(), Flow(), composer, context_packer=packer_, telemetry=telemetry)


def _request() -> TurnRequest:
    return TurnRequest(owner="u", channel="web", message="Tacet Field là gì?", turn_id=uuid4())


async def test_flag_off_hands_the_composer_exactly_what_it_got_before() -> None:
    composer = Composer()
    _ = [event async for event in _service(composer, None).run(_request())]

    (_, evidence, context) = composer.calls[0]
    assert evidence == (EVIDENCE,)
    assert evidence[0].text == "Fact."
    assert context["web"] == () and context["attachments"] == ()


async def test_flag_on_packs_evidence_and_records_only_token_counts() -> None:
    capture = OtelCapture()
    composer = Composer()
    service = _service(composer, packer(), capture.telemetry)

    _ = [
        event async for event in service.run(replace(_request(), attachment_notes=("CANARY-img",)))
    ]

    (_, evidence, context) = composer.calls[0]
    assert evidence[0].text == "[canon: https://w/P]\nFact."
    assert evidence[0].evidence_id == EVIDENCE.evidence_id
    assert context["attachments"] == ("CANARY-img",)
    (pack_span,) = [
        s for s in capture.spans_named("ai.step") if s.attributes["chisa.step"] == "context_pack"
    ]
    counts = {k: v for k, v in pack_span.attributes.items() if k.startswith("chisa.pack.tokens.")}
    assert set(counts) == {f"chisa.pack.tokens.{s.value}" for s in PackSection}
    assert counts["chisa.pack.tokens.canon"] > 0
    assert all(isinstance(v, int) for v in counts.values())
    assert "CANARY" not in capture.attribute_text()
    assert "Fact" not in capture.attribute_text()


@pytest.mark.parametrize("flag", [None])
async def test_no_pack_span_when_the_flag_is_off(flag) -> None:
    capture = OtelCapture()
    _ = [event async for event in _service(Composer(), flag, capture.telemetry).run(_request())]

    steps = {s.attributes["chisa.step"] for s in capture.spans_named("ai.step")}
    assert "context_pack" not in steps


def test_a_stored_quote_drops_only_the_packer_label() -> None:
    from app.domain.services.knowledge.context_packer import without_source_label

    assert without_source_label("[canon: Rover]\nRover wakes.") == "Rover wakes."
    assert without_source_label("[note] stays\nbody") == "[note] stays\nbody"
    assert without_source_label("Rover wakes.") == "Rover wakes."
