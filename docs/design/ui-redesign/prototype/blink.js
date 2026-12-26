// Procedural blink (spec 10.10d, tech 2.17): a live character's micro-expression, not a decorative loop (spec 14, NM14
// exception). Pure timing and composition, with an injectable RNG, for node --test.
import { EYE_RULES } from './morph-pose.js';

// Off until the 3D agent ships a clean E_Close: the 22:26 GLB still shows the rejected closed-eye strip (owner, 26/12).
export const BLINK_ENABLED = false;

export const BLINK_TIMING = Object.freeze({
  interval: Object.freeze([2.5, 6]),   // s between blinks, uniform random
  doubleChance: 0.15,                  // share of blinks followed by a second one
  doubleGap: 0.18,                     // s from the end of the first blink to the start of the second
  close: 0.07, hold: 0.03, open: 0.12, // s; about 220 ms per blink
});

const easeIn = (t) => t * t;
const easeOut = (t) => 1 - (1 - t) * (1 - t);

// Lid weight 0..1 at `t` seconds into one blink: ease-in close, hold shut, ease-out open.
export function blinkProfile(t, timing = BLINK_TIMING) {
  const { close, hold, open } = timing;
  if (t <= 0 || t >= close + hold + open) return 0;
  if (t < close) return easeIn(t / close);
  if (t < close + hold) return 1;
  return 1 - easeOut((t - close - hold) / open);
}

// Park-Miller generator so tests can fix the blink schedule.
export function seededRng(seed = 1) {
  let s = seed % 2147483647 || 1;
  return () => (s = (s * 16807) % 2147483647) / 2147483647;
}

// Steps the blink clock. `canStart` false (offscreen, outfit dissolve) lets a running blink finish but starts none and
// freezes the countdown. Reduced motion keeps the blink but never doubles it.
export function createBlinker({ rng = Math.random, reduced = false, timing = BLINK_TIMING } = {}) {
  const length = timing.close + timing.hold + timing.open;
  const nextWait = () => timing.interval[0] + rng() * (timing.interval[1] - timing.interval[0]);
  let wait = nextWait(), phase = -1, doubleQueued = false, isSecond = false;
  return {
    step(dt, canStart = true) {
      if (phase >= 0) {
        phase += dt;
        if (phase < length) return blinkProfile(phase, timing);
        phase = -1;
        isSecond = doubleQueued; doubleQueued = false;
        wait = isSecond ? timing.doubleGap : nextWait();
      }
      if (!canStart) return 0;
      wait -= dt;
      if (wait > 0) return 0;
      phase = 0;
      doubleQueued = !isSecond && !reduced && rng() < timing.doubleChance;
      return 0;
    },
  };
}

// Blink = max(clip E_Close, procedural); other lid closers shrink by (1 - blink) so the eye never closes twice over.
// While gated off, E_Close is silenced so no clip key reaches the screen either.
export function composeBlink(pose, procedural, eyes = EYE_RULES, enabled = BLINK_ENABLED) {
  if (!pose.has(eyes.blink)) return pose;
  if (!enabled) { pose.set(eyes.blink, 0); return pose; }
  const blink = Math.max(pose.get(eyes.blink), procedural);
  pose.set(eyes.blink, blink);
  eyes.others.forEach((n) => { if (pose.has(n)) pose.set(n, pose.get(n) * (1 - blink)); });
  return pose;
}
