// Shared view input for the live models (spec 10.10, 10.11, tech 2.16): yaw with inertia and brake, clamped zoom,
// cooperative wheel (plain wheel scrolls the page, Ctrl/Cmd + wheel or trackpad pinch zooms), pinch, keyboard, reset.
// Pure helpers are exported for node --test.

export const IDLE_YAW_DIRECTION = +1;   // CCW from above, front moves left to right (particle stage rule)
export const INERTIA_DAMPING = 3;       // 1/s: a fling settles in about one second
export const BRAKE_DAMPING = 18;        // 1/s: a flick against the idle direction stops within ~250 ms
export const RAD_PER_PX = 0.008;
export const ZOOM_PER_WHEEL_PX = 0.0015;
export const ZOOM_KEY_STEP = 0.1;
export const YAW_KEY_STEP = Math.PI / 12;
export const FLING_HOLD_MS = 80;         // holding still longer than this before release means no fling
export const HINT_COOLDOWN_MS = 4000;    // the "hold Ctrl to zoom" hint shows at most once per this interval

export const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

// One frame of free rotation: omega relaxes towards the idle speed, braking hard when it spins the wrong way.
export function stepOmega(omega, idleSpeed, dt) {
  const idle = IDLE_YAW_DIRECTION * idleSpeed;
  const wrongWay = idleSpeed > 0 && Math.sign(omega) === -IDLE_YAW_DIRECTION;
  const rate = wrongWay ? BRAKE_DAMPING : INERTIA_DAMPING;
  return idle + (omega - idle) * Math.exp(-dt * rate);
}

// Zoom is 0 (full body) .. 1 (closest); a wheel notch of ~100 px moves 0.15.
export function zoomFromWheel(zoom, deltaY, limits) {
  return clamp(zoom - deltaY * ZOOM_PER_WHEEL_PX, limits.min, limits.max);
}

export function zoomFromPinch(zoom, startZoom, startDistance, distance, limits) {
  if (startDistance <= 0) return zoom;
  return clamp(startZoom + Math.log(distance / startDistance), limits.min, limits.max);
}

// Cooperative gesture: only Ctrl/Cmd + wheel zooms (browsers send trackpad pinch as ctrl+wheel); a plain wheel scrolls.
export function wheelAction(e) {
  return e.ctrlKey || e.metaKey ? 'zoom' : 'scroll';
}

export function shouldShowHint(now, lastShown, cooldown = HINT_COOLDOWN_MS) {
  return lastShown === null || now - lastShown >= cooldown;
}

// Maps a key to a view command, or null so the key keeps its normal page behaviour.
export function keyCommand(key) {
  switch (key) {
    case '+': case '=': return { zoom: +ZOOM_KEY_STEP };
    case '-': case '_': return { zoom: -ZOOM_KEY_STEP };
    case 'ArrowLeft': return { yaw: -YAW_KEY_STEP };
    case 'ArrowRight': return { yaw: +YAW_KEY_STEP };
    case '0': case 'Home': return { reset: true };
    default: return null;
  }
}

// Cooperative zoom for one stage surface (spec 10.11a), shared by every live stage on a page: Ctrl/Cmd + wheel (and
// trackpad pinch, which browsers send as ctrl + wheel) zooms and is cancelled so the browser never page-zooms; a plain
// wheel is left alone so the page keeps scrolling, and only shows the hint. Two touch pointers pinch. The listeners sit on
// `el` alone, so only the stage under the pointer reacts and two stages on one page never fight.
export function bindZoomGestures(el, { get, set, limits = { min: 0, max: 1 }, onScrollHint = null, keys = false }) {
  const pointers = new Map();
  let pinch = null, hintShown = null;
  const apply = (z) => set(clamp(z, limits.min, limits.max));
  el.addEventListener('wheel', (e) => {
    if (wheelAction(e) === 'zoom') { e.preventDefault(); apply(zoomFromWheel(get(), e.deltaY, limits)); return; }
    const now = performance.now();
    if (onScrollHint && shouldShowHint(now, hintShown)) { hintShown = now; onScrollHint(); }
  }, { passive: false });
  el.addEventListener('pointerdown', (e) => {
    pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (pointers.size === 2) { const [a, b] = [...pointers.values()]; pinch = { d: Math.hypot(a.x - b.x, a.y - b.y), zoom: get() }; }
  });
  el.addEventListener('pointermove', (e) => {
    if (!pointers.has(e.pointerId)) return;
    pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (!pinch || pointers.size !== 2) return;
    const [a, b] = [...pointers.values()];
    apply(zoomFromPinch(get(), pinch.zoom, pinch.d, Math.hypot(a.x - b.x, a.y - b.y), limits));
  });
  const end = (e) => { pointers.delete(e.pointerId); if (pointers.size < 2) pinch = null; };
  el.addEventListener('pointerup', end); el.addEventListener('pointercancel', end);
  if (keys) el.addEventListener('keydown', (e) => {
    const cmd = keyCommand(e.key);
    if (!cmd?.zoom) return;
    e.preventDefault(); apply(get() + cmd.zoom);
  });
  return { zoomBy: (step) => apply(get() + step), pinching: () => pinch !== null };
}

// Binds pointer, wheel and keyboard input on `el` to a view state { yaw, omega, zoom }. Returns { tick(dt), reset() }.
export function bindView(el, view, { idleSpeed = 0, limits = { min: 0, max: 1 }, home = { yaw: 0, zoom: 1 }, reduced = false, onScrollHint = null } = {}) {
  let drag = null;
  const reset = () => { view.yaw = home.yaw; view.zoom = home.zoom; view.omega = 0; };
  // Registered first, so a second finger turns the drag into a pinch before the drag handler below runs.
  const zoom = bindZoomGestures(el, { get: () => view.zoom, set: (z) => { view.zoom = z; }, limits, onScrollHint });

  el.addEventListener('pointerdown', (e) => {
    if (zoom.pinching()) { drag = null; return; }
    drag = { x: e.clientX, t: performance.now() }; view.omega = 0;
    try { el.setPointerCapture(e.pointerId); } catch { /* synthetic pointers have no capture target */ }
  });
  el.addEventListener('pointermove', (e) => {
    if (zoom.pinching()) { drag = null; return; }
    if (!drag) return;
    const now = performance.now(), d = (e.clientX - drag.x) * RAD_PER_PX;
    view.yaw += d;
    view.omega += (d / Math.max(0.008, (now - drag.t) / 1000) - view.omega) * 0.5;
    drag = { x: e.clientX, t: now };
  });
  const end = () => {
    if (drag && (performance.now() - drag.t > FLING_HOLD_MS || reduced)) view.omega = 0;
    drag = null;
  };
  el.addEventListener('pointerup', end); el.addEventListener('pointercancel', end);
  const zoomBy = zoom.zoomBy;
  el.addEventListener('keydown', (e) => {
    const cmd = keyCommand(e.key);
    if (!cmd) return;
    e.preventDefault();
    if (cmd.reset) reset();
    if (cmd.zoom) zoomBy(cmd.zoom);
    if (cmd.yaw) { view.yaw += cmd.yaw; view.omega = 0; }
  });

  return {
    reset,
    zoomBy,
    tick(dt) {
      if (drag || zoom.pinching()) return;
      view.omega = reduced ? 0 : stepOmega(view.omega, idleSpeed, dt);
      view.yaw += view.omega * dt;
    },
  };
}
