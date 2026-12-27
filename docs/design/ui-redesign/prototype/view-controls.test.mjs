// Rotation and zoom rules for the live models: node --test docs/design/ui-redesign/prototype/
import test from 'node:test';
import assert from 'node:assert/strict';
import { stepOmega, zoomFromWheel, zoomFromPinch, keyCommand, wheelAction, shouldShowHint, HINT_COOLDOWN_MS } from './view-controls.js';

const settle = (omega, idle, seconds, dt = 1 / 60) => {
  let w = omega, t = 0, stoppedAt = null;
  while (t < seconds) { const prev = w; w = stepOmega(w, idle, dt); t += dt; if (stoppedAt === null && Math.sign(prev) !== Math.sign(w)) stoppedAt = t; }
  return { w, stoppedAt };
};

test('a flick against the idle direction stops within 250 ms, then turns the idle way', () => {
  const idle = (6 * Math.PI) / 180;
  const { w, stoppedAt } = settle(-6, idle, 2);
  assert.ok(stoppedAt !== null && stoppedAt <= 0.25, `stopped at ${stoppedAt}`);
  assert.ok(Math.abs(w - idle) < 0.01);
});

test('with idle off (Chisa) a fling coasts to rest and never springs back', () => {
  let w = 4, yaw = 0, minW = Infinity;
  for (let i = 0; i < 180; i += 1) { w = stepOmega(w, 0, 1 / 60); yaw += w / 60; minW = Math.min(minW, w); }
  assert.ok(minW >= 0, 'never reverses');
  assert.ok(Math.abs(w) < 0.02);
  assert.ok(yaw > 1, 'kept the dragged angle');
});

test('zoom is clamped by wheel and pinch', () => {
  const limits = { min: 0, max: 1 };
  assert.equal(zoomFromWheel(1, -500, limits), 1);
  assert.equal(zoomFromWheel(0, 900, limits), 0);
  assert.ok(Math.abs(zoomFromWheel(0.5, 100, limits) - 0.35) < 1e-9);
  assert.equal(zoomFromPinch(0.5, 0.5, 100, 1000, limits), 1);
  assert.ok(zoomFromPinch(0.5, 0.5, 100, 50, limits) < 0.5);
});

test('keys map to zoom, rotate and reset; other keys stay with the page', () => {
  assert.ok(keyCommand('+').zoom > 0);
  assert.ok(keyCommand('-').zoom < 0);
  assert.ok(keyCommand('ArrowLeft').yaw < 0);
  assert.equal(keyCommand('0').reset, true);
  assert.equal(keyCommand('ArrowDown'), null);
  assert.equal(keyCommand('a'), null);
});

test('a plain wheel scrolls the page; only Ctrl or Cmd + wheel (and trackpad pinch) zooms', () => {
  assert.equal(wheelAction({ ctrlKey: false, metaKey: false, deltaY: 100 }), 'scroll');
  assert.equal(wheelAction({ ctrlKey: true, metaKey: false, deltaY: 100 }), 'zoom');
  assert.equal(wheelAction({ ctrlKey: false, metaKey: true, deltaY: -40 }), 'zoom');
  assert.equal(wheelAction({ shiftKey: true, deltaY: 100 }), 'scroll');
});

test('the zoom hint shows once, then waits out its cooldown', () => {
  assert.equal(shouldShowHint(1000, null), true);
  assert.equal(shouldShowHint(1000 + HINT_COOLDOWN_MS - 1, 1000), false);
  assert.equal(shouldShowHint(1000 + HINT_COOLDOWN_MS, 1000), true);
});

// bindZoomGestures with a minimal event target: only the bound element reacts, ctrl-wheel is cancelled, a plain wheel is not.
import { bindZoomGestures } from './view-controls.js';
function fakeEl() {
  const handlers = {};
  return { addEventListener: (t, f) => { (handlers[t] ||= []).push(f); }, fire: (t, e) => (handlers[t] || []).forEach((f) => f(e)) };
}
const wheel = (o) => ({ deltaY: -100, ctrlKey: false, metaKey: false, prevented: false, preventDefault() { this.prevented = true; }, ...o });

test('ctrl + wheel zooms the bound stage and blocks browser page zoom; a plain wheel scrolls and only hints', () => {
  const a = fakeEl(), b = fakeEl(), z = { a: 1, b: 1 };
  let hints = 0;
  bindZoomGestures(a, { get: () => z.a, set: (v) => { z.a = v; }, limits: { min: 0.7, max: 1.6 }, onScrollHint: () => { hints += 1; } });
  bindZoomGestures(b, { get: () => z.b, set: (v) => { z.b = v; }, limits: { min: 0.7, max: 1.6 } });
  const zoomEvt = wheel({ ctrlKey: true });
  a.fire('wheel', zoomEvt);
  assert.ok(zoomEvt.prevented);
  assert.ok(Math.abs(z.a - 1.15) < 1e-9);
  assert.equal(z.b, 1);
  const plain = wheel();
  a.fire('wheel', plain);
  assert.equal(plain.prevented, false);
  assert.equal(hints, 1);
});

test('two pointers pinch within the limits and report pinching until one lifts', () => {
  const el = fakeEl(), z = { v: 1 };
  const g = bindZoomGestures(el, { get: () => z.v, set: (v) => { z.v = v; }, limits: { min: 0.7, max: 1.6 } });
  el.fire('pointerdown', { pointerId: 1, clientX: 0, clientY: 0 });
  assert.equal(g.pinching(), false);
  el.fire('pointerdown', { pointerId: 2, clientX: 100, clientY: 0 });
  assert.equal(g.pinching(), true);
  el.fire('pointermove', { pointerId: 2, clientX: 1000, clientY: 0 });
  assert.equal(z.v, 1.6);
  el.fire('pointerup', { pointerId: 2 });
  assert.equal(g.pinching(), false);
});
