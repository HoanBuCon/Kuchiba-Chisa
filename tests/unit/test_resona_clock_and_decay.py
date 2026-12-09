"""EMO-001, EMO-009: injected clock drives engine and circadian phase; decay-on-read is pure."""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest

from app.config.settings import Settings
from app.domain.entities.emotion import EmotionState
from app.domain.services.emotion_engine import EmotionEngine
from app.domain.services.state_manager import StateManager
from app.infrastructure.knowledge import personal_context as personal_context_module

NOW_MS = 1_800_000_000_000
HOUR_MS = 3_600_000
USER = UUID(int=11)
NEUTRAL = {"reaction": "neutral", "user_stance": "neutral", "intensity": 0.3, "variance": 0.0}


def _angry(updated_at: int = NOW_MS) -> EmotionState:
    return EmotionState(user_id=USER, irritation=0.95, updated_at=updated_at)


def test_engine_uses_the_injected_clock_not_the_wall_clock() -> None:
    state = _angry()
    EmotionEngine().update(state, sentiment_analysis=NEUTRAL, now_ms=NOW_MS + 3 * HOUR_MS)
    assert state.updated_at == NOW_MS + 3 * HOUR_MS
    assert state.irritation < 0.01


def test_same_fixed_clock_gives_identical_results() -> None:
    first, second = _angry(), _angry()
    engine = EmotionEngine()
    engine.update(first, sentiment_analysis=NEUTRAL, now_ms=NOW_MS + HOUR_MS)
    engine.update(second, sentiment_analysis=NEUTRAL, now_ms=NOW_MS + HOUR_MS)
    assert first == second


def test_a_clock_running_backwards_decays_nothing() -> None:
    state = _angry()
    EmotionEngine().update(state, sentiment_analysis=NEUTRAL, now_ms=NOW_MS - HOUR_MS)
    assert state.irritation > 0.9


@pytest.mark.parametrize(
    ("hour", "phase"),
    [(7, "Morning Refresh"), (12, "Midday Rest"), (19, "Cozy Evening"), (1, "Midnight Whisper")],
)
def test_circadian_phase_follows_the_passed_time(hour: int, phase: str) -> None:
    now = datetime(2026, 12, 9, hour, 0, tzinfo=ZoneInfo("Asia/Ho_Chi_Minh"))
    assert StateManager.get_circadian_context(now)[0] == phase
    assert f"CIRCADIAN AMBIENT: {phase}" in StateManager.format_state(_angry(), now=now)


def test_decayed_is_pure_and_keeps_the_stored_timestamp() -> None:
    stored = _angry()
    shown = EmotionEngine.decayed(stored, NOW_MS + 3 * HOUR_MS)
    assert shown.irritation < 0.01
    assert stored.irritation == 0.95
    assert shown.updated_at == stored.updated_at == NOW_MS


def test_decayed_keeps_attachment_and_pulls_trust_toward_half() -> None:
    stored = EmotionState(user_id=USER, trust=0.95, attachment=0.9, updated_at=NOW_MS)
    shown = EmotionEngine.decayed(stored, NOW_MS + 7 * 24 * HOUR_MS)
    assert shown.attachment == pytest.approx(0.9)
    assert shown.trust == pytest.approx(0.725, abs=0.01)


def _loader(monkeypatch: pytest.MonkeyPatch, stored: EmotionState, *, decay_on_read: bool):
    @asynccontextmanager
    async def sessions():
        yield SimpleNamespace(commit=AsyncMock())

    emotion_repo = MagicMock(get_emotion_state=AsyncMock(return_value=stored))
    user_repo = MagicMock(get_or_create_user=AsyncMock())
    memory_off = SimpleNamespace(allows_long_term_memory=False)
    monkeypatch.setattr(personal_context_module, "SqlAlchemyUserRepository", lambda _: user_repo)
    monkeypatch.setattr(
        personal_context_module, "SqlAlchemyEmotionRepository", lambda _: emotion_repo
    )
    monkeypatch.setattr(
        personal_context_module, "SqlAlchemyPrivacyPreferenceRepository", MagicMock()
    )
    monkeypatch.setattr(
        personal_context_module, "resolve_memory_policy", AsyncMock(return_value=memory_off)
    )
    return personal_context_module.PostgresPersonalContext(
        sessions, MagicMock(), MagicMock(), MagicMock(), decay_on_read=decay_on_read
    )


@pytest.mark.asyncio
async def test_flag_on_shows_decayed_emotion_and_leaves_the_stored_row(monkeypatch) -> None:
    stored = _angry(updated_at=int((datetime.now().timestamp() - 3 * 3600) * 1000))
    loader = _loader(monkeypatch, stored, decay_on_read=True)

    prompt_context = await loader.load("owner", is_guest=False, question="q")
    caption_emotion = await loader.current_emotion("owner")

    assert prompt_context.emotion.irritation < 0.01
    assert caption_emotion is not None and caption_emotion.irritation < 0.01
    assert stored.irritation == 0.95


@pytest.mark.asyncio
async def test_flag_off_returns_the_stored_emotion_untouched(monkeypatch) -> None:
    stored = _angry(updated_at=int((datetime.now().timestamp() - 3 * 3600) * 1000))
    loader = _loader(monkeypatch, stored, decay_on_read=False)

    assert (await loader.load("owner", is_guest=False, question="q")).emotion is stored
    assert await loader.current_emotion("owner") is stored


def test_decay_on_read_flag_defaults_off() -> None:
    assert Settings.model_fields["RESONA_V3_DECAY_ON_READ"].default is False
