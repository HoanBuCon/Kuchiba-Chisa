// Resonance ring (spec 6.9, round 8): Chisa's red thread drawn as a closed frequency wave around her.
// It moves only when the mood changes (a ripple runs once round the ring, NM14), and never under reduced motion.

const POINTS = 240;
const RADIUS = 92;                 // in the ring's 200-unit viewBox
const MAX_AMP = 0.05;              // wave height at full intensity, as a share of the radius
const RIPPLE_AMP = 0.6;            // extra height carried by the travelling ripple
const RIPPLE_HARMONICS = 28;
const RIPPLE_WIDTH = 0.35;         // radians, the spread of the travelling bump
const RIPPLE_TRAVEL = Math.PI * 1.2;
const CHANGE_S = 1.6;
const TOP = -Math.PI / 2;

// One frequency per dominant dimension: calm moods are long slow waves, irritation is tight and jagged.
export const HARMONICS = Object.freeze({ joy: 9, sadness: 4, trust: 6, attachment: 7, irritation: 15, shyness: 8, curiosity: 11, comfort: 5 });
export const CALM_HARMONICS = 3;
export const CALM_AMP = 0.12;

const shape = (theta, harmonics) => 0.7 * Math.sin(harmonics * theta) + 0.3 * Math.sin((2 * harmonics + 1) * theta + 1.3);
const clamp01 = (x) => Math.min(1, Math.max(0, x));
const easeInOut = (t) => t * t * (3 - 2 * t);

// Radius factor at angle theta while blending wave `a` into wave `b` (e in 0..1) with a ripple centred at rippleAt.
export function waveRadius(theta, { a, b = a, e = 1, ripple = 0, rippleAt = TOP }) {
  const d = Math.atan2(Math.sin(theta - rippleAt), Math.cos(theta - rippleAt));
  const bump = ripple * Math.exp(-(d * d) / (2 * RIPPLE_WIDTH * RIPPLE_WIDTH));
  const wave = (1 - e) * a.amp * shape(theta, a.harmonics) + e * b.amp * shape(theta, b.harmonics);
  return 1 + MAX_AMP * (wave + RIPPLE_AMP * bump * Math.sin(RIPPLE_HARMONICS * theta));
}

// Closed SVG path of the wave, centred on the origin.
export function wavePath(state, radius = RADIUS, points = POINTS) {
  let d = '';
  for (let i = 0; i < points; i += 1) {
    const theta = (i / points) * Math.PI * 2, r = radius * waveRadius(theta, state);
    d += `${i ? 'L' : 'M'}${(r * Math.cos(theta)).toFixed(2)} ${(r * Math.sin(theta)).toFixed(2)}`;
  }
  return `${d}Z`;
}

// The wave a mood resolves to: its dimension's frequency, height from that dimension's intensity.
export function waveFor(label, intensity) {
  if (!label || !(label in HARMONICS)) return { harmonics: CALM_HARMONICS, amp: CALM_AMP };
  return { harmonics: HARMONICS[label], amp: Math.max(CALM_AMP, clamp01(intensity)) };
}

export function createWaveRing(path, { reduced = false } = {}) {
  let shown = waveFor(null), raf = 0;
  path.setAttribute('d', wavePath({ a: shown }));
  const run = (from, to) => {
    cancelAnimationFrame(raf);
    const t0 = performance.now();
    const frame = (now) => {
      const t = Math.min(1, (now - t0) / 1000 / CHANGE_S), e = easeInOut(t);
      path.setAttribute('d', wavePath({ a: from, b: to, e, ripple: Math.sin(Math.PI * t), rippleAt: TOP + RIPPLE_TRAVEL * e }));
      if (t < 1) raf = requestAnimationFrame(frame);
    };
    raf = requestAnimationFrame(frame);
  };
  return {
    set(label, intensity) {
      const next = waveFor(label, intensity);
      if (next.harmonics === shown.harmonics && Math.abs(next.amp - shown.amp) < 0.02) return;
      const from = shown; shown = next;
      if (reduced) { path.setAttribute('d', wavePath({ a: next })); return; }
      run(from, next);
    },
    current: () => ({ ...shown }),
  };
}
