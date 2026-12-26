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
