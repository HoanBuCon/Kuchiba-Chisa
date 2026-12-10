import math
import time
from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Any

from app.domain.entities.emotion import EmotionState
from app.domain.services.emotion_engine import EmotionDelta, EmotionEngine
from app.domain.services.resona import acts, appraisal

AMBIENT_CHANNELS = ("joy", "sadness", "irritation", "shyness", "curiosity", "comfort")

# One room can move a channel at most this far per turn, however strong the stimulus.
MAX_STIMULUS_PER_TURN = 0.30


@dataclass(frozen=True)
class NoticeLevels:
    """The channel values from which the room note names a mood."""

    irritation_high: float
    irritation_mild: float
    sadness: float
    festive_joy: float
    festive_shyness: float
    joy: float
    curiosity: float
    comfort: float
    # Template of the mild-irritation note; {irritation} and {joy} are filled in.
    mild_irritation_note: str = (
        "Phòng chat vừa có chút trêu đùa rôm rả xen lẫn phụng phịu hờn dỗi nhẹ "
        "(Khó chịu: {irritation:.2f}, Vui vẻ: {joy:.2f})."
    )


# Owner approved this wording on 2026-12-11: a tense room is not playful teasing.
TENSE_ROOM_NOTE = (
    "Phòng chat đang hơi căng, vừa có người to tiếng "
    "(Khó chịu: {irritation:.2f}, Vui vẻ: {joy:.2f}). "
    "Hãy giữ sự điềm tĩnh với người đang nói chuyện với em."
)

LEGACY_LEVELS = NoticeLevels(0.40, 0.20, 0.40, 0.60, 0.20, 0.50, 0.50, 0.60)

# How far above its resting value a channel must sit before the room is said to feel it.
NOTICEABLE_SHIFT = 0.10
FESTIVE_JOY_SHIFT = 0.20


class AmbientMoodManager:
    """
    Manages Server-Level Ambient Emotional Resonance using continuous exponential decay.
    
    In a shared community/group environment, Chisa's transient emotional channels
    (joy, sadness, irritation, shyness, curiosity, comfort) form a collective living
    ambient state across all interactions in the server. Relational bonds (trust, attachment)
    remain strictly individual per user.
    """

    # The room relaxes to the same resting point as the speaker, so blending never fakes a mood.
    KUUDERE_BASELINE: dict[str, float] = {
        name: EmotionEngine.BASELINES[name] for name in AMBIENT_CHANNELS
    }

    # Levels measured from the shared baseline, so the note still names a mood the room can reach.
    SHIFT_LEVELS = NoticeLevels(
        irritation_high=0.40,
        irritation_mild=0.20,
        sadness=0.40,
        festive_joy=KUUDERE_BASELINE["joy"] + FESTIVE_JOY_SHIFT,
        festive_shyness=0.20,
        joy=KUUDERE_BASELINE["joy"] + NOTICEABLE_SHIFT,
        curiosity=KUUDERE_BASELINE["curiosity"] + NOTICEABLE_SHIFT,
        comfort=KUUDERE_BASELINE["comfort"] + NOTICEABLE_SHIFT,
        mild_irritation_note=TENSE_ROOM_NOTE,
    )

    # Half-life of 30 minutes (1800 seconds) for transient mood return to equilibrium
    HALF_LIFE_SECONDS: float = 1800.0
    TAU: float = HALF_LIFE_SECONDS / math.log(2)  # ~2597.07 seconds

    @classmethod
    def calculate_decay(
        cls,
        stored_state: dict[str, Any] | None,
        current_time: float | None = None,
    ) -> dict[str, float]:
        """
        Applies exponential decay towards the Kuudere baseline:
        E(t) = Baseline + (Stored - Baseline) * exp(-delta_t / tau)
        """
        now = current_time if current_time is not None else time.time()
        if not stored_state or not isinstance(stored_state, dict):
            return dict(cls.KUUDERE_BASELINE)

        last_updated = float(stored_state.get("last_updated_at", now))
        delta_t = max(0.0, now - last_updated)
        decay_factor = math.exp(-delta_t / cls.TAU)

        decayed = {}
        for channel, baseline_val in cls.KUUDERE_BASELINE.items():
            stored_val = float(stored_state.get(channel, baseline_val))
            decayed_val = baseline_val + (stored_val - baseline_val) * decay_factor
            # Clamp between 0.0 and 1.0
            decayed[channel] = max(0.0, min(1.0, round(decayed_val, 4)))

        return decayed

    @classmethod
    def stimulus_delta(
        cls, before: EmotionState, sentiment: Mapping[str, Any], gain: float = 1.0
    ) -> dict[str, float]:
        """
        What this turn alone adds to the room: no decay of the speaker's own mood, bounded per turn.
        A room hears many speakers, so `gain` scales one speaker's stimulus before the bound.
        """
        # A clock in the future gives zero elapsed time, so the engine's decay term is exactly zero.
        fresh = replace(before, updated_at=int(time.time() * 1000) + 60_000)
        # Only the legacy schema carries `reaction`; the act schema is appraised, not matrix-read.
        if "reaction" in sentiment:
            delta: EmotionDelta = EmotionEngine().update(fresh, sentiment_analysis=dict(sentiment))
        else:
            labels = acts.appraisal_labels(sentiment)
            delta = appraisal.appraise(fresh, *labels) if labels else EmotionDelta()
        return {
            name: max(
                -MAX_STIMULUS_PER_TURN,
                min(MAX_STIMULUS_PER_TURN, gain * float(getattr(delta, name))),
            )
            for name in AMBIENT_CHANNELS
        }

    @classmethod
    def blend_ambient_into_emotion(
        cls,
        emotion: EmotionState,
        ambient_mood: Mapping[str, float],
        weights: Mapping[str, float],
    ) -> None:
        """
        Prompt value = baseline + personal deviation + w * room deviation, so a room mood
        colours the speaker's mood instead of replacing it (EMO-006).
        """
        for name in AMBIENT_CHANNELS:
            base = cls.KUUDERE_BASELINE[name]
            personal = float(getattr(emotion, name, base))
            room = float(ambient_mood.get(name, base))
            blended = base + (personal - base) + weights.get(name, 0.0) * (room - base)
            setattr(emotion, name, max(0.0, min(1.0, blended)))

    @classmethod
    def synthesize_ambient_into_emotion(
        cls,
        emotion: EmotionState,
        ambient_mood: dict[str, float],
    ) -> None:
        """
        Blends the server-level ambient mood into the speaker's transient emotion channels.
        Trust and Attachment remain untouched (strictly individual).
        """
        if not ambient_mood:
            return

        emotion.joy = ambient_mood.get("joy", emotion.joy)
        emotion.sadness = ambient_mood.get("sadness", emotion.sadness)
        emotion.irritation = ambient_mood.get("irritation", emotion.irritation)
        emotion.shyness = ambient_mood.get("shyness", getattr(emotion, "shyness", 0.0))
        emotion.curiosity = ambient_mood.get("curiosity", getattr(emotion, "curiosity", 0.20))
        emotion.comfort = ambient_mood.get("comfort", getattr(emotion, "comfort", 0.50))

    @classmethod
    def extract_ambient_snapshot(
        cls,
        emotion: EmotionState,
        timestamp: float | None = None,
    ) -> dict[str, Any]:
        """
        Captures the post-interaction transient emotion channels to persist as the new
        Server-Level Ambient State.
        """
        now = timestamp if timestamp is not None else time.time()
        return {
            "joy": max(0.0, min(1.0, round(emotion.joy, 4))),
            "sadness": max(0.0, min(1.0, round(emotion.sadness, 4))),
            "irritation": max(0.0, min(1.0, round(emotion.irritation, 4))),
            "shyness": max(0.0, min(1.0, round(getattr(emotion, "shyness", 0.0), 4))),
            "curiosity": max(0.0, min(1.0, round(getattr(emotion, "curiosity", 0.20), 4))),
            "comfort": max(0.0, min(1.0, round(getattr(emotion, "comfort", 0.50), 4))),
            "last_updated_at": now,
        }

    @classmethod
    def describe_ambient_mood(
        cls, ambient: Mapping[str, float] | None, levels: NoticeLevels = LEGACY_LEVELS
    ) -> str:
        """
        Generates a natural, humanized Vietnamese description of the server-level ambient emotional state.
        """
        if not ambient or not isinstance(ambient, Mapping):
            return "Bầu không khí trong phòng chat đang ở trạng thái điềm tĩnh, êm đềm và thanh thản."

        joy = float(ambient.get("joy", 0.40))
        sadness = float(ambient.get("sadness", 0.10))
        irritation = float(ambient.get("irritation", 0.10))
        comfort = float(ambient.get("comfort", 0.50))
        curiosity = float(ambient.get("curiosity", 0.20))
        shyness = float(ambient.get("shyness", 0.0))

        # 1. Extreme or High Irritation
        if irritation >= levels.irritation_high:
            return f"Bầu không khí phòng chat đang có phần căng thẳng, ồn ào và hơi khó chịu (Khó chịu: {irritation:.2f}, Bình yên: {comfort:.2f}). Hãy giữ sự điềm tĩnh và chừng mực."
        if irritation >= levels.irritation_mild:
            return levels.mild_irritation_note.format(irritation=irritation, joy=joy)

        # 2. High Sadness / Melancholy
        if sadness >= levels.sadness:
            return f"Không gian phòng chat đang lắng đọng, có chút trầm tư và u buồn man mác (Buồn bã: {sadness:.2f}, Bình yên: {comfort:.2f}). Hãy đối thoại với sự dịu dàng, lắng nghe."

        # 3. High Joy / Cheerful Festivity
        if joy >= levels.festive_joy and shyness >= levels.festive_shyness:
            return f"Bầu không khí phòng chat đang rất nhộn nhịp, ngọt ngào và tràn ngập niềm vui (Vui vẻ: {joy:.2f}, Ngại ngùng: {shyness:.2f})."
        if joy >= levels.joy:
            return f"Bầu không khí phòng chat đang rộn ràng, vui tươi và thoải mái (Vui vẻ: {joy:.2f}, Bình yên: {comfort:.2f})."

        # 4. High Curiosity / Analytical Discussions
        if curiosity >= levels.curiosity:
            return f"Mọi người trong phòng đang sôi nổi thảo luận, tìm tòi và chia sẻ kiến thức mới (Hiếu kỳ: {curiosity:.2f}, Bình yên: {comfort:.2f})."

        # 5. High Comfort / Cozy Sanctuary
        if comfort >= levels.comfort:
            return f"Bầu không khí phòng chat đang rất ấm cúng, êm đềm, thư thái và bình yên (Bình yên: {comfort:.2f}, Vui vẻ: {joy:.2f})."

        # 6. Baseline
        return f"Bầu không khí phòng chat đang ở trạng thái điềm tĩnh, hài hòa và ấm áp ngầm (Bình yên: {comfort:.2f}, Vui vẻ: {joy:.2f})."
