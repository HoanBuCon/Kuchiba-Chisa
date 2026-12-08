"""Lore channels: a missing query vector drops the dense channels, not the lexical one (REL-005)."""

from unittest.mock import MagicMock

from app.infrastructure.knowledge.qdrant_lore_index import QdrantLoreIndex


def _channels(vector, own_titles=("Chisa",), mentioned=("Chisa",)):
    index = QdrantLoreIndex(MagicMock(), "lore")
    return index._channels("text", vector, own_titles, mentioned, 10)


def test_all_channels_run_with_a_vector() -> None:
    channels, weights = _channels([0.1])

    assert len(channels) == len(weights) == 4


def test_only_the_lexical_channel_runs_without_a_vector() -> None:
    channels, weights = _channels([])

    assert len(channels) == len(weights) == 1
    assert channels[0].using != "dense"
