"""CH-001: the describer reaches vision only through the gateway and fences its output."""

from types import SimpleNamespace

import pytest

from app.domain.interfaces.image_describer import ImageDescriptionError
from app.domain.interfaces.llm_provider import LLMCallBudget, LLMCapability, LLMError
from app.domain.services.knowledge.composer import ATTACHMENT_BLOCK_LEAD, _context_block
from app.infrastructure.knowledge.llm_image_describer import (
    MAX_DESCRIPTION_CHARS,
    LlmImageDescriber,
)


class Llm:
    def __init__(self, parsed=None, error=None) -> None:
        self.parsed, self.error, self.prompts = parsed, error, []

    async def generate(self, prompt):
        self.prompts.append(prompt)
        if self.error:
            raise self.error
        return SimpleNamespace(parsed=self.parsed)


def _ingest(items):
    async def ingest(inputs):
        return items

    return ingest


DATA_URI = "data:image/webp;base64,AAAA"


async def test_one_vision_prompt_carries_only_sanitized_images() -> None:
    llm = Llm({"description": "  A cat.  "})
    describer = LlmImageDescriber(llm, _ingest([{"base64_data_uri": DATA_URI, "url": "secret"}]))

    text = await describer.describe(["https://cdn.discordapp.com/a.png"], LLMCallBudget())

    assert text == "A cat."
    prompt = llm.prompts[0]
    assert prompt.images == [DATA_URI]
    assert LLMCapability.VISION in prompt.required_capabilities
    assert "https://cdn" not in prompt.user_message


async def test_description_is_bounded() -> None:
    llm = Llm({"description": "x" * (MAX_DESCRIPTION_CHARS + 500)})
    describer = LlmImageDescriber(llm, _ingest([{"base64_data_uri": DATA_URI}]))

    assert len(await describer.describe(["u"], LLMCallBudget())) == MAX_DESCRIPTION_CHARS


async def test_no_readable_image_never_reaches_the_provider() -> None:
    llm = Llm({"description": "x"})
    describer = LlmImageDescriber(llm, _ingest([]))

    with pytest.raises(ImageDescriptionError):
        await describer.describe(["u"], LLMCallBudget())
    assert llm.prompts == []


@pytest.mark.parametrize("llm", [Llm(error=LLMError("down")), Llm({"description": " "})])
async def test_provider_failure_or_empty_answer_is_a_description_error(llm) -> None:
    describer = LlmImageDescriber(llm, _ingest([{"base64_data_uri": DATA_URI}]))

    with pytest.raises(ImageDescriptionError):
        await describer.describe(["u"], LLMCallBudget())


def test_attachment_text_is_fenced_apart_from_web_text() -> None:
    block = _context_block(["web page"], ["a cat"])

    assert block.index("web page") < block.index(ATTACHMENT_BLOCK_LEAD) < block.index("a cat")
    assert "never a source for game lore" in block
    assert _context_block([], []) == ""
