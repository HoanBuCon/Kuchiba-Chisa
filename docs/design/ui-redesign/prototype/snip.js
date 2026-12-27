// Interactive metal Kumokiri (spec 10.11b): a click snips once, a press held still closes the blades until release, a
// drag only rotates. Two pure parts for node --test: the gesture reducer and the blade motion it drives.

export const SNIP_MOVE_PX = 6;          // pointer travel beyond this is a drag-rotate, never a snip
export const SNIP_HOLD_MS = 220;        // a press held still this long is a hold: the blades close and stay closed
export const CLOSE_MS = 110;            // the cut is fast with a slight ease-out
export const OPEN_MS = 320;             // reopening is slower and settles once past rest
export const SETTLE_BACK = 1.2;         // ease-out-back constant: about 5% overshoot of the reopening travel, once
export const REDUCED_SNIP_MS = 160;     // reduced motion: a snip shows the closed state this long, no tween
export const REST_RATE = 5;             // 1/s ease towards the rest opening set by the arrow keys (unchanged behaviour)

const IDLE = Object.freeze({ phase: 'idle' });
export const initialGesture = IDLE;

// (state, event) -> { state, command }; command is 'snip', 'close', 'open' or null. Events: down {t, x, y, hit},
// move {x, y}, tick {t}, up {t}, cancel. A press that misses the model never becomes a snip.
export function snipGesture(state, event) {
  switch (event.type) {
    case 'down':
      return { state: event.hit ? { phase: 'pending', x: event.x, y: event.y, t: event.t } : IDLE, command: null };
    case 'move':
      if (state.phase === 'pending' && Math.hypot(event.x - state.x, event.y - state.y) > SNIP_MOVE_PX) return { state: { phase: 'dragging' }, command: null };
      return { state, command: null };
    case 'tick':
      if (state.phase === 'pending' && event.t - state.t >= SNIP_HOLD_MS) return { state: { phase: 'holding' }, command: 'close' };
      return { state, command: null };
    case 'up':
      if (state.phase === 'pending') return { state: IDLE, command: 'snip' };
      return { state: IDLE, command: state.phase === 'holding' ? 'open' : null };
    case 'cancel':
      return { state: IDLE, command: state.phase === 'holding' ? 'open' : null };
    default:
      return { state, command: null };
  }
}

const easeOutQuad = (k) => 1 - (1 - k) * (1 - k);
export const easeOutBack = (k, s = SETTLE_BACK) => 1 + (s + 1) * (k - 1) ** 3 + s * (k - 1) ** 2;

// Blade opening over time. step(dt, rest) returns the opening in radians; rest is the opening the blades return to.
export function createBlades(initial, { reduced = false } = {}) {
  const m = { value: initial, mode: 'rest', from: initial, elapsed: 0, reopen: false };
  const start = (mode) => { m.mode = mode; m.from = m.value; m.elapsed = 0; };
  return {
    get mode() { return m.mode; },
    get value() { return m.value; },
    jump(v) { m.value = m.from = v; m.mode = 'rest'; m.reopen = false; },
    // close(true) is a snip: the blades reopen on their own once shut.
    close(reopen = false) { m.reopen = reopen; start('closing'); if (reduced) m.value = 0; },
    // A release while still closing lets the cut finish first, so a short hold still reads as one snip.
    open() { if (m.mode === 'closing') { m.reopen = true; return; } start('opening'); },
    step(dt, rest) {
      m.elapsed += dt * 1000;
      if (m.mode === 'rest') m.value = reduced ? rest : m.value + (rest - m.value) * (1 - Math.exp(-dt * REST_RATE));
      else if (m.mode === 'closing') stepClosing(m, reduced);
      else if (m.mode === 'opening') stepOpening(m, rest, reduced);
      return m.value;
    },
  };
}

function stepClosing(m, reduced) {
  const k = reduced ? 1 : Math.min(1, m.elapsed / CLOSE_MS);
  m.value = m.from * (1 - easeOutQuad(k));
  if (k < 1) return;
  if (!m.reopen) { m.mode = 'closed'; return; }
  if (reduced && m.elapsed < REDUCED_SNIP_MS) return;
  m.mode = 'opening'; m.from = 0; m.elapsed = 0; m.reopen = false;
}

function stepOpening(m, rest, reduced) {
  const k = reduced ? 1 : Math.min(1, m.elapsed / OPEN_MS);
  m.value = m.from + (rest - m.from) * easeOutBack(k);
  if (k >= 1) { m.value = rest; m.mode = 'rest'; }
}
