"""The emotion engines suite B can play on: today's, and RESONA v2 as production runs it."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, fields, replace
from typing import Any, Protocol
from uuid import UUID

from app.config.settings import settings
from app.domain.entities.emotion import EmotionState
from app.domain.services.community.ambient_manager import AMBIENT_CHANNELS, AmbientMoodManager
from app.domain.services.context_builder import ContextBuilder
from app.domain.services.emotion_engine import EmotionEngine
from app.domain.services.persona_v2 import CompanionContextBuilder, LabelledCompanionContextBuilder
from app.domain.services.resona import acts, sitting
from app.domain.services.resona.intimacy import intimacy_tier as live_intimacy_tier
from app.domain.services.resona.turn_update import (
    ResonaFlags,
    apply_in_memory,
    appraised_view,
    build_mutation,
)

_ANONYMOUS = UUID(int=0)
# Every RESONA flag on, as the beta deployment runs them.
_FLAGS = ResonaFlags(decay_on_read=True, relationship_on=True, mood_on=True)
_MS_PER_SECOND = 1000


def intimacy_tier(trust: float, attachment: float, irritation: float) -> int:
    """K0..K3 exactly as the live turn picks it (ADR-0010), from a scenario's channels."""
    probe = EmotionState(
        user_id=_ANONYMOUS, trust=trust, attachment=attachment, irritation=irritation
    )
    return int(live_intimacy_tier(probe))


@dataclass
class Room:
    """The shared mood of a guild room; Redis keeps it in production."""

    stored: dict[str, Any] | None = None


@dataclass(frozen=True)
class PromptInputs:
    """What the prompt is built from: the emotion it shows and the room note, if any."""

    emotion: EmotionState
    ambient_note: str | None


class Engine(Protocol):
    """What a scenario needs from an emotion engine; a new engine plugs in here."""

    name: str
    builder: type[ContextBuilder]
    # True when a separate call labels the message before the reply, as production does.
    labels_first: bool

    def view(self, state: EmotionState, now_ms: int) -> EmotionState: ...

    def prompt_inputs(
        self,
        state: EmotionState,
        note: str | None,
        room: Room | None,
        now_ms: int,
        sentiment: Mapping[str, Any] | None = None,
        message: str | None = None,
    ) -> PromptInputs: ...

    def script(self, sentiment: Mapping[str, Any]) -> Mapping[str, Any]: ...

    def apply(
        self,
        state: EmotionState,
        sentiment: Mapping[str, Any],
        *,
        message: str,
        now_ms: int,
        room: Room | None,
    ) -> None: ...

    def tier(self, state: EmotionState, now_ms: int) -> int: ...


class CurrentEngine:
    """The engine that ships today, fed with the S0 sentiment."""

    name = "current"
    builder: type[ContextBuilder] = CompanionContextBuilder
    labels_first = False

    def __init__(self) -> None:
        self._engine = EmotionEngine()

    def view(self, state: EmotionState, now_ms: int) -> EmotionState:
        return state

    def prompt_inputs(
        self,
        state: EmotionState,
        note: str | None,
        room: Room | None,
        now_ms: int,
        sentiment: Mapping[str, Any] | None = None,
        message: str | None = None,
    ) -> PromptInputs:
        return PromptInputs(state, note)

    def script(self, sentiment: Mapping[str, Any]) -> Mapping[str, Any]:
        return sentiment

    def apply(
        self,
        state: EmotionState,
        sentiment: Mapping[str, Any],
        *,
        message: str,
        now_ms: int,
        room: Room | None,
    ) -> None:
        # Read before the engine stamps the new time on the state, as the production stage does.
        for column, value in sitting.reunion_fields(state, now_ms).items():
            setattr(state, column, value)
        self._engine.update(state, sentiment_analysis=dict(sentiment), now_ms=now_ms)

    def tier(self, state: EmotionState, now_ms: int) -> int:
        return intimacy_tier(state.trust, state.attachment, state.irritation)


def ambient_weights() -> dict[str, float]:
    """The per-channel room weights the composition root builds when the blend flag is on."""
    return {
        "joy": settings.RESONA_AMBIENT_WEIGHT_JOY,
        "sadness": settings.RESONA_AMBIENT_WEIGHT_SADNESS,
        "irritation": settings.RESONA_AMBIENT_WEIGHT_IRRITATION,
        "shyness": settings.RESONA_AMBIENT_WEIGHT_SHYNESS,
        "curiosity": settings.RESONA_AMBIENT_WEIGHT_CURIOSITY,
        "comfort": settings.RESONA_AMBIENT_WEIGHT_COMFORT,
    }


class ResonaV2Engine:
    """A turn as production runs it with every RESONA flag on: decay on read, bond, mood,
    appraisal and the room blend. A separate call labels `{user_act, strength}` before the reply,
    the prompt shows `appraised_view` of it, and state moves through `build_mutation`."""

    name = "resona_v2"
    builder: type[ContextBuilder] = LabelledCompanionContextBuilder
    labels_first = True

    def __init__(self) -> None:
        self._engine = EmotionEngine()
        self._weights = ambient_weights()

    def view(self, state: EmotionState, now_ms: int) -> EmotionState:
        """Decayed to now, then hysteresis on the directive, as the prompt reads it (EMO-009)."""
        return appraised_view(self._engine, state, None, _FLAGS, now_ms=now_ms)

    def prompt_inputs(
        self,
        state: EmotionState,
        note: str | None,
        room: Room | None,
        now_ms: int,
        sentiment: Mapping[str, Any] | None = None,
        message: str | None = None,
    ) -> PromptInputs:
        shown = appraised_view(
            self._engine, state, sentiment, _FLAGS, now_ms=now_ms, message=message
        )
        if room is None:
            return PromptInputs(shown, None)
        ambient = (
            AmbientMoodManager.calculate_decay(room.stored, now_ms / _MS_PER_SECOND)
            if room.stored
            else {}
        )
        blended = shown.read_with(speaker=shown)
        AmbientMoodManager.blend_ambient_into_emotion(blended, ambient, self._weights)
        note = AmbientMoodManager.describe_ambient_mood(
            ambient or None, AmbientMoodManager.SHIFT_LEVELS
        )
        return PromptInputs(blended, note)

    def script(self, sentiment: Mapping[str, Any]) -> Mapping[str, Any]:
        """A scripted legacy label becomes the act it maps to; `user_act` labels pass through."""
        if "user_act" in sentiment:
            return sentiment
        act, strength = acts.act_and_strength(sentiment)
        return {"user_act": act, "strength": strength}

    def apply(
        self,
        state: EmotionState,
        sentiment: Mapping[str, Any],
        *,
        message: str,
        now_ms: int,
        room: Room | None,
    ) -> None:
        before = self.view(state, now_ms)
        stored = replace(state)
        mutation = build_mutation(
            self._engine,
            state,
            sentiment,
            relationship_on=True,
            mood_on=True,
            appraisal_on=True,
            message=message,
            now_ms=now_ms,
        )
        moved = apply_in_memory(stored, mutation, state.updated_at)
        for column in fields(moved):
            setattr(state, column.name, getattr(moved, column.name))
        if room is not None:
            self._feed_room(room, before, sentiment, now_ms)

    def _feed_room(
        self, room: Room, before: EmotionState, sentiment: Mapping[str, Any], now_ms: int
    ) -> None:
        """What the community store does on a turn: decay the room, then add the stimulus."""
        now = now_ms / _MS_PER_SECOND
        delta = AmbientMoodManager.stimulus_delta(
            before, sentiment, settings.RESONA_AMBIENT_STIMULUS_GAIN
        )
        decayed = AmbientMoodManager.calculate_decay(room.stored, now)
        room.stored = {
            **{name: max(0.0, min(1.0, decayed[name] + delta[name])) for name in AMBIENT_CHANNELS},
            "last_updated_at": now,
        }

    def tier(self, state: EmotionState, now_ms: int) -> int:
        return int(live_intimacy_tier(self.view(state, now_ms)))


ENGINES: dict[str, Callable[[], Engine]] = {
    CurrentEngine.name: CurrentEngine,
    ResonaV2Engine.name: ResonaV2Engine,
}
