// Prototype stand-ins for the solid models (spec 10.10, tech 2.15): Blender stills driven by the same rotation and outfit rules
// the runtime renderer will use. Production renders the GLBs live; these images only prove framing, materials and policy.
import { selectOutfit, resolveClip } from './outfit-policy.js';

const ASSETS = '/frontend/public/game-assets/';
const REDUCED = matchMedia('(prefers-reduced-motion: reduce)').matches || new URLSearchParams(location.search).has('reduced');
const FADE_MS = 240;                       // outfit and clip crossfade; instant under reduced motion
const IDLE_YAW_DIRECTION = +1;             // CCW from above, front moves left to right (same rule as the particle stage)
const AUTO_YAW_SPEED = 6;                  // deg/s
const IDLE_EASE_S = 1, BRAKE_DAMPING = 18; // see particles.js: same release rule
const DEG_PER_PX = 0.45;
const DIMS = ['joy', 'sadness', 'trust', 'attachment', 'irritation', 'shyness', 'curiosity', 'comfort'];

let manifest = null;
async function loadManifest() {
  if (!manifest) manifest = fetch(ASSETS + 'manifest.json').then((r) => (r.ok ? r.json() : null)).catch(() => null);
  return manifest;
}

function crossfade(img, src) {
  if (img.dataset.src === src) return;
  img.dataset.src = src;
  if (REDUCED) { img.src = src; return; }
  const next = new Image(); next.src = src;
  next.decode().catch(() => {}).then(() => {
    img.animate([{ opacity: 1 }, { opacity: 0.15 }], { duration: FADE_MS / 2, easing: 'ease-in' }).finished.then(() => {
      img.src = src; img.animate([{ opacity: 0.15 }, { opacity: 1 }], { duration: FADE_MS / 2, easing: 'ease-out' });
    });
  });
}

// Solid Kumokiri: 24-frame turntable per open state, drag to turn, idle auto-turn CCW, ArrowUp/Down opens and closes.
export async function mountKumokiri(root) {
  const m = await loadManifest(), st = m && m.stills && m.stills.kumokiri;
  if (!st) return null;
  const img = root.querySelector('img'), frames = st.frames, step = st.stepDeg;
  let yaw = 0, omega = REDUCED ? 0 : IDLE_YAW_DIRECTION * AUTO_YAW_SPEED, state = 'closed', drag = null, last = 0;
  const src = () => ASSETS + st.pattern.replace('{state}', state).replace('{index}', String(((Math.round(yaw / step) % frames) + frames) % frames).padStart(2, '0'));
  const show = () => { img.src = src(); };
  // preload so turning never waits on the network
  st.states.forEach((s) => { for (let k = 0; k < frames; k += 1) new Image().src = ASSETS + st.pattern.replace('{state}', s).replace('{index}', String(k).padStart(2, '0')); });
  const tick = (t) => {
    const dt = Math.min(0.05, last ? (t - last) / 1000 : 0); last = t;
    if (!drag && !REDUCED) {
      const idle = IDLE_YAW_DIRECTION * AUTO_YAW_SPEED, rate = Math.sign(omega) === -IDLE_YAW_DIRECTION ? BRAKE_DAMPING : 3 / IDLE_EASE_S;
      omega = idle + (omega - idle) * Math.exp(-dt * rate); yaw += omega * dt;
    }
    show(); requestAnimationFrame(tick);
  };
  root.addEventListener('pointerdown', (e) => { drag = { x: e.clientX, t: performance.now() }; omega = 0; root.setPointerCapture?.(e.pointerId); });
  root.addEventListener('pointermove', (e) => { if (!drag) return; const now = performance.now(), d = (e.clientX - drag.x) * DEG_PER_PX; yaw += d; omega += (d / Math.max(0.008, (now - drag.t) / 1000) - omega) * 0.5; drag = { x: e.clientX, t: now }; });
  const end = () => { if (drag && performance.now() - drag.t > 80) omega = 0; if (REDUCED) omega = 0; drag = null; };
  root.addEventListener('pointerup', end); root.addEventListener('pointercancel', end);
  root.addEventListener('keydown', (e) => {
    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') { e.preventDefault(); yaw += e.key === 'ArrowRight' ? step : -step; }
    if (e.key === 'ArrowUp' || e.key === 'ArrowDown') { e.preventDefault(); state = e.key === 'ArrowUp' ? 'open' : 'closed'; }
  });
  requestAnimationFrame(tick);
  return { setOpen(open) { state = open ? 'open' : 'closed'; }, state: () => ({ yaw: +yaw.toFixed(2), omega: +omega.toFixed(3), state }) };
}

// Chisa bust: outfit from selectOutfit (hysteresis, per turn), clip from resolveClip with the README's low/high bands.
export async function mountChisa(root, { onChange, followEmotion = () => true } = {}) {
  const m = await loadManifest(), st = m && m.stills && m.stills.chisa;
  const img = root.querySelector('img');
  if (!st) return null;
  const clips = new Set(st.clips);
  let memo = { shown: 'default', pending: null, held: 0 }, emotions = Object.fromEntries(DIMS.map((d) => [d, 0.2]));
  const dominant = () => DIMS.reduce((a, d) => (emotions[d] > emotions[a] ? d : a), DIMS[0]);
  const render = () => {
    const label = dominant(), clip = resolveClip(memo.shown, emotions[label] > 0.25 ? label : null, emotions[label], clips) || 'idle';
    crossfade(img, ASSETS + st.pattern.replace('{outfit}', memo.shown).replace('{clip}', clip));
    root.dataset.outfit = memo.shown;
    if (onChange) onChange({ outfit: memo.shown, clip, pending: memo.pending, held: memo.held });
  };
  render();
  return {
    setEmotions(next) { emotions = { ...emotions, ...next }; render(); },
    // One chat turn: the outfit policy only advances on turns, never on slider drags, as in production.
    turn() { memo = selectOutfit(emotions, memo, undefined, { followEmotion: followEmotion() }); render(); },
    state: () => ({ ...memo, emotions }),
  };
}
