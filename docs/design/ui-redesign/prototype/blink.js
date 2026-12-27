// Procedural blink (spec 10.10d, tech 2.17): a live character's micro-expression, not a decorative loop (spec 14, NM14
// exception). Pure timing and composition, with an injectable RNG, for node --test.
import { EYE_RULES } from './morph-pose.js';

// Rollback switch: the v6 face GLBs ship a clean E_Close with E_CloseHide / E_CloseReopen (3D agent, 27/12).
export const BLINK_ENABLED = true;

// Measured frame by frame from the game video: close 100 ms, hold 100-167 ms, open 150 ms with a tail to 267 ms.
export const BLINK_TIMING = Object.freeze({
  interval: Object.freeze([2.5, 6]),   // s between blinks, uniform random
  doubleChance: 0.15,                  // share of blinks followed by a second one
  doubleGap: 0.18,                     // s from the end of the first blink to the start of the second
  close: 0.1,                          // s, ease-in
  hold: Object.freeze([0.1, 0.167]),   // s shut, uniform random per blink (mean 133 ms)
  open: 0.267,                         // s to fully open; the cubic ease-out is over 90 % open by 150 ms
});

// The two helper morphs of the v6 face, in blink weight w (0 open, 1 shut).
export const BLINK_MORPHS = Object.freeze({
  hide: Object.freeze([0.8, 1]),       // E_CloseHide: tucks the eyeball and lash edge away only near full shut
  reopen: Object.freeze([0.45, 0.8]),  // E_CloseReopen: the reopening lid shape, faded out as the lid nears shut
});
const OPEN_BLINK = Object.freeze({ weight: 0, opening: false });

// GLSL smoothstep, so the values match the 3D agent's reference shader.
export const smoothstep = (a, b, x) => { const t = Math.min(1, Math.max(0, (x - a) / (b - a))); return t * t * (3 - 2 * t); };
const easeIn = (t) => t * t;
const easeOutCubic = (t) => 1 - (1 - t) ** 3;

// Blink state at `t` seconds into one blink that holds shut for `hold` s: lid weight and whether the lid is reopening.
export function blinkProfile(t, hold, timing = BLINK_TIMING) {
  const { close, open } = timing;
  if (t <= 0 || t >= close + hold + open) return OPEN_BLINK;
  if (t < close) return { weight: easeIn(t / close), opening: false };
  if (t < close + hold) return { weight: 1, opening: false };
  return { weight: 1 - easeOutCubic((t - close - hold) / open), opening: true };
}

// E_Close and its two helpers for one blink state; E_CloseReopen is 0 while closing or holding.
export function blinkMorphs({ weight: w, opening }, rules = BLINK_MORPHS) {
  return {
    close: w,
    hide: smoothstep(...rules.hide, w),
    reopen: opening ? Math.min(2 * w, 1) * (1 - smoothstep(...rules.reopen, w)) : 0,
  };
}

// Park-Miller generator so tests can fix the blink schedule.
export function seededRng(seed = 1) {
  let s = seed % 2147483647 || 1;
  return () => (s = (s * 16807) % 2147483647) / 2147483647;
}

const between = (rng, [lo, hi]) => lo + rng() * (hi - lo);

// Steps the blink clock and returns { weight, opening }. `canStart` false (offscreen, outfit dissolve) lets a running
// blink finish but starts none and freezes the countdown. Reduced motion keeps the blink but never doubles it.
export function createBlinker({ rng = Math.random, reduced = false, timing = BLINK_TIMING } = {}) {
  let wait = between(rng, timing.interval), phase = -1, hold = 0, doubleQueued = false, isSecond = false;
  return {
    step(dt, canStart = true) {
      if (phase >= 0) {
        phase += dt;
        if (phase < timing.close + hold + timing.open) return blinkProfile(phase, hold, timing);
        phase = -1;
        isSecond = doubleQueued; doubleQueued = false;
        wait = isSecond ? timing.doubleGap : between(rng, timing.interval);
      }
      if (!canStart) return OPEN_BLINK;
      wait -= dt;
      if (wait > 0) return OPEN_BLINK;
      phase = 0; hold = between(rng, timing.hold);
      doubleQueued = !isSecond && !reduced && rng() < timing.doubleChance;
      return OPEN_BLINK;
    },
  };
}

// Writes the blink after the clips (which key none of the three blink morphs): E_Close and its helpers come from the
// procedural state, and every other lid closer shrinks by (1 - w) so the eye never closes twice over. Brows untouched.
export function composeBlink(pose, blink, eyes = EYE_RULES) {
  if (!pose.has(eyes.blink)) return pose;
  const m = blinkMorphs(blink);
  pose.set(eyes.blink, m.close);
  if (pose.has(eyes.blinkHide)) pose.set(eyes.blinkHide, m.hide);
  if (pose.has(eyes.blinkReopen)) pose.set(eyes.blinkReopen, m.reopen);
  eyes.others.forEach((n) => { if (pose.has(n)) pose.set(n, pose.get(n) * (1 - m.close)); });
  return pose;
}
