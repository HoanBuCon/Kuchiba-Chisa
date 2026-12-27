// Emotion -> one whole body clip, and the timed crossfade between clips (spec 10.10b, tech 2.17). Pure, for node --test.
// Rotation-blending two clips breaks their contacts (clasped hands part, hands stop in mid-air; pose survey 27/12),
// so a state always plays exactly one clip and two clips only overlap during a short crossfade.
import { resolveClip } from './outfit-policy.js';

export const DIMS = Object.freeze(['joy', 'sadness', 'trust', 'attachment', 'irritation', 'shyness', 'curiosity', 'comfort']);

// Tier 0 idle, 1 `<label>_low`, 2 `<label>`. A tier is entered at its edge and left only below edge - HYSTERESIS.
// 0.25 is the middle of the old 0.15-0.35 fade-in; 0.5 is resolveClip's LOW_BAND_LIMIT, so stills and live agree.
export const TIER_EDGES = Object.freeze([0.25, 0.5]);
export const HYSTERESIS = 0.05;
// The shown label stays until another dimension leads it by more than this, so two near-equal values do not alternate.
export const LABEL_MARGIN = 0.05;
export const CROSSFADE_S = 0.5, REDUCED_CROSSFADE_S = 0.15;

const clamp01 = (v) => Math.min(1, Math.max(0, v));
const smooth = (t) => t * t * (3 - 2 * t);
const value = (emotions, dim) => Number(emotions?.[dim] ?? 0);

export function dominant(emotions) {
  return DIMS.reduce((a, d) => (value(emotions, d) > value(emotions, a) ? d : a), DIMS[0]);
}

function stickyLabel(emotions, previous) {
  const lead = dominant(emotions);
  if (!previous || previous === lead) return lead;
  return value(emotions, lead) - value(emotions, previous) > LABEL_MARGIN ? lead : previous;
}

const rawTier = (v) => TIER_EDGES.filter((edge) => v >= edge).length;

// Moves from the previous tier one edge at a time: up at the edge, down only past the hysteresis band.
export function tierFor(v, previousTier = null) {
  let tier = previousTier ?? rawTier(v);
  while (tier < TIER_EDGES.length && v >= TIER_EDGES[tier]) tier += 1;
  while (tier > 0 && v < TIER_EDGES[tier - 1] - HYSTERESIS) tier -= 1;
  return tier;
}

// previous: the last selection ({ label, tier }) or null. Missing clips fall back through resolveClip.
export function selectPose(emotions, outfit, clips, previous = null) {
  if (!emotions) return { label: null, tier: 0, clip: resolveClip(outfit, null, 0, clips) };
  const label = stickyLabel(emotions, previous?.label);
  const tier = tierFor(value(emotions, label), previous?.label === label ? previous.tier : null);
  const clip = resolveClip(outfit, tier ? label : null, tier - 1, clips);
  return { label, tier, clip };
}

// Clip weights over time: the shown mix eases to one clip; retargeting mid-way starts from wherever it is.
export function createCrossfade(initial = 'idle') {
  let from = {}, to = initial, t = 1, duration = CROSSFADE_S;
  const weights = () => {
    const k = smooth(clamp01(t)), out = {};
    for (const [name, w] of Object.entries(from)) if (w * (1 - k) > 1e-4) out[name] = w * (1 - k);
    out[to] = (out[to] ?? 0) + k;
    return out;
  };
  return {
    play(clip, seconds = CROSSFADE_S) {
      if (clip === to) return false;
      from = weights(); to = clip; t = 0; duration = Math.max(1e-3, seconds);
      return true;
    },
    step(dt) { t = Math.min(1, t + dt / duration); return weights(); },
    weights,
    target: () => to,
    progress: () => clamp01(t),
    done: () => t >= 1,
  };
}
