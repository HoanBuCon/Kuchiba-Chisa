// Emotion -> clip weights and their tween (spec 10.10b, tech 2.17). Pure, so the renderer only applies numbers.
import { resolveClip } from './outfit-policy.js';

export const DIMS = Object.freeze(['joy', 'sadness', 'trust', 'attachment', 'irritation', 'shyness', 'curiosity', 'comfort']);
export const SHOW_FROM = 0.15, SHOW_FULL = 0.35;   // dominant value where its loop starts to show and fully replaces idle
export const HIGH_FROM = 0.5, HIGH_SPAN = 0.4;     // README blend h = clamp((v - 0.5) / 0.4) between _low and full
export const BLEND_S = 0.6, REDUCED_BLEND_S = 0.15;

const clamp01 = (v) => Math.min(1, Math.max(0, v));
const smooth = (t) => t * t * (3 - 2 * t);

export function dominant(emotions) {
  return DIMS.reduce((a, d) => (Number(emotions[d] ?? 0) > Number(emotions[a] ?? 0) ? d : a), DIMS[0]);
}

// Target weight per clip name, summing to 1. Missing clips fall back through resolveClip.
export function targetWeights(emotions, outfit, clips) {
  const label = dominant(emotions), v = Number(emotions[label] ?? 0);
  const shown = smooth(clamp01((v - SHOW_FROM) / (SHOW_FULL - SHOW_FROM)));
  const high = clamp01((v - HIGH_FROM) / HIGH_SPAN);
  const weights = {};
  const add = (name, w) => { if (name && w > 0) weights[name] = (weights[name] ?? 0) + w; };
  add(resolveClip(outfit, null, 0, clips), 1 - shown);
  add(resolveClip(outfit, label, 0, clips), shown * (1 - high));
  add(resolveClip(outfit, label, 1, clips), shown * high);
  return { label, weights };
}

// A tween from the weights shown now to a new target; retargeting mid-way starts from wherever it is.
export function createTween() {
  let from = {}, to = {}, t = 1, duration = BLEND_S;
  const value = () => {
    const k = smooth(clamp01(t)), out = {};
    for (const name of new Set([...Object.keys(from), ...Object.keys(to)])) {
      const w = (from[name] ?? 0) + ((to[name] ?? 0) - (from[name] ?? 0)) * k;
      if (w > 1e-4) out[name] = w;
    }
    return out;
  };
  return {
    retarget(next, seconds = BLEND_S) { from = value(); to = next; t = 0; duration = Math.max(1e-3, seconds); },
    step(dt) { t = Math.min(1, t + dt / duration); return value(); },
    value,
    done: () => t >= 1,
  };
}
