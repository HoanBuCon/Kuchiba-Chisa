"""The completed event carries RESONA's mood valence beside the eight dimensions (EMO-001)."""

from uuid import uuid4

import pytest

from app.domain.entities.emotion import EMOTION_DIMENSIONS, EmotionState
from tests.unit.test_chat_turns import _events, _request
from tests.unit.test_core_memory import Personal, _service


class Moody(Personal):
    def __init__(self, valence: float | None) -> None:
        super().__init__()
        self.valence = valence
        self.reads = 0

    async def current_emotion(self, owner):
        self.reads += 1
        if self.valence is None:
            return None
        return EmotionState(user_id=uuid4(), mood_valence=self.valence)


async def _completed(personal):
    service, _, _ = _service(personal)
    return (await _events(service, _request()))[-1].data


@pytest.mark.parametrize(
    ("stored", "sent"),
    [(0.42, 0.42), (-0.0001, -0.0001), (0.0, 0.0), (1.7, 1.0), (-3.0, -1.0)],
)
async def test_completed_event_carries_the_mood_valence_within_its_range(stored, sent) -> None:
    data = await _completed(Moody(stored))

    assert data["mood_valence"] == sent


async def test_mood_valence_is_null_without_an_emotion_state() -> None:
    data = await _completed(Moody(None))

    assert data["mood_valence"] is None


async def test_mood_valence_leaves_the_emotion_keys_and_reads_unchanged() -> None:
    personal = Moody(-0.5)

    data = await _completed(personal)

    assert set(data["emotions"]) == set(EMOTION_DIMENSIONS)
    assert set(data) == {
        "turn_id",
        "thread_id",
        "response",
        "citations",
        "status",
        "degraded",
        "replayed",
        "image",
        "emotions",
        "emotion_caption",
        "mood_valence",
    }
    assert personal.reads == 1
