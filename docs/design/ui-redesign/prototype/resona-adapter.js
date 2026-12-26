// Adapter from the `completed` turn event (app/application/turns/delivery.py) to the model's view of emotion (tech 2.17).
// The event carries `emotions` (the 8 EMOTION_DIMENSIONS, 0..1) or null for guests and memory-off turns, and
// `mood_valence` (-1..1, null without state; SRS v2.8.6 8.2). Null or missing valence falls back to the dimension rule.
import { DIMS, dominant } from './emotion-blend.js';
import { OUTFIT_POLICY } from './outfit-policy.js';

export const NEUTRAL = Object.freeze({ emotions: null, label: null, intensity: 0, attachment: 0, negative: false });

const unit = (v) => (Number.isFinite(v) ? Math.min(1, Math.max(0, v)) : 0);

export function readTurnEvent(event, policy = OUTFIT_POLICY) {
  const raw = event && event.emotions;
  if (!raw || typeof raw !== 'object') return NEUTRAL; // no personal state: default outfit, idle clip
  const emotions = Object.fromEntries(DIMS.map((d) => [d, unit(Number(raw[d]))]));
  const valence = event.mood_valence == null ? NaN : Number(event.mood_valence);
  if (Number.isFinite(valence)) emotions.mood_valence = Math.min(1, Math.max(-1, valence));
  const label = dominant(emotions);
  const negative = Number.isFinite(valence)
    ? valence < policy.valence.enter
    : Math.max(...policy.negative.dims.map((d) => emotions[d])) >= policy.negative.enter;
  return { emotions, label, intensity: emotions[label], attachment: emotions.attachment, negative };
}
