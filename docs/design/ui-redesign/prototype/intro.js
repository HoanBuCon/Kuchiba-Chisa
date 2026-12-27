// First-view intros (spec 10.12): each section plays its own intro once per page load, the first time it scrolls into
// view. Pure state, injectable IntersectionObserver, for node --test. No storage: a fresh page load is a fresh first view.

export const INTRO_THRESHOLD = 0.35;     // share of the section that must be visible before its intro starts
export const REDUCED_FADE_MS = 150;      // reduced motion: an end-state cut, or at most this short fade

const prefersReduced = () => typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches;

// Marks `el` with data-intro = pending | playing | done. Handlers registered with onPlay run once, when the section is
// first seen, or straight away if it already was (a model that finishes loading late still gets its intro). Reduced
// motion skips to done and hands handlers { reduced: true } so they snap to the end state.
export function firstView(el, { threshold = INTRO_THRESHOLD, reduced = prefersReduced(), IO = globalThis.IntersectionObserver } = {}) {
  const handlers = [], resumers = [];
  let state = reduced || !IO ? 'done' : 'pending', observer = null;
  const set = (s) => { state = s; el.dataset.intro = s; };
  const run = (fn) => fn({ reduced: reduced || !IO });
  set(state);
  const api = {
    get state() { return state; },
    onPlay(fn) { handlers.push(fn); if (state !== 'pending') run(fn); return api; },
    // Called when a paused intro comes back on screen, for loops that stopped while it was away.
    onResume(fn) { resumers.push(fn); return api; },
    // The section's own animation calls this when it lands; the observer stops and the pause flag clears.
    complete() { set('done'); el.removeAttribute?.('data-intro-paused'); observer?.disconnect(); observer = null; },
  };
  if (state === 'pending') {
    observer = new IO((entries) => {
      for (const e of entries) {
        if (state === 'pending' && e.isIntersecting && e.intersectionRatio >= threshold) { set('playing'); handlers.forEach(run); }
        // While playing, CSS-driven parts pause off-screen like the canvases do.
        if (state !== 'playing') continue;
        const wasPaused = !!el.hasAttribute?.('data-intro-paused');
        el.toggleAttribute?.('data-intro-paused', !e.isIntersecting);
        if (wasPaused && e.isIntersecting) resumers.forEach((fn) => fn());
      }
    }, { threshold: [0, threshold] });
    observer.observe(el);
  }
  return api;
}

// Intro clock driven by frame deltas, so it stops with the render loop when the section is off-screen or the tab hidden.
export function introClock(durationS) {
  let t = 0;
  return { step(dt) { t = Math.min(durationS, t + dt); return t / durationS; }, get value() { return t / durationS; } };
}
