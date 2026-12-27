import { test } from 'node:test';
import assert from 'node:assert/strict';
import { snipGesture, initialGesture, createBlades, easeOutBack, SNIP_MOVE_PX, SNIP_HOLD_MS, CLOSE_MS, OPEN_MS, REDUCED_SNIP_MS } from './snip.js';

const run = (events) => events.reduce(({ state, commands }, e) => {
  const r = snipGesture(state, e);
  return { state: r.state, commands: r.command ? [...commands, r.command] : commands };
}, { state: initialGesture, commands: [] });

test('a quick click on the model is one snip', () => {
  assert.deepEqual(run([{ type: 'down', t: 0, x: 10, y: 10, hit: true }, { type: 'tick', t: 100 }, { type: 'up', t: 120 }]).commands, ['snip']);
});

test('a press held still closes after the hold time and opens on release', () => {
  const r = run([{ type: 'down', t: 0, x: 0, y: 0, hit: true }, { type: 'tick', t: SNIP_HOLD_MS - 1 }, { type: 'tick', t: SNIP_HOLD_MS }, { type: 'tick', t: 900 }, { type: 'up', t: 1000 }]);
  assert.deepEqual(r.commands, ['close', 'open']);
  assert.equal(r.state.phase, 'idle');
});

test('moving past the threshold is a drag-rotate: no snip, no hold', () => {
  const r = run([{ type: 'down', t: 0, x: 0, y: 0, hit: true }, { type: 'move', x: SNIP_MOVE_PX + 1, y: 0 }, { type: 'tick', t: 2000 }, { type: 'up', t: 2100 }]);
  assert.deepEqual(r.commands, []);
});

test('small jitter under the threshold still counts as a click', () => {
  assert.deepEqual(run([{ type: 'down', t: 0, x: 0, y: 0, hit: true }, { type: 'move', x: 3, y: 4 }, { type: 'up', t: 90 }]).commands, ['snip']);
});

test('a press that misses the model does nothing', () => {
  assert.deepEqual(run([{ type: 'down', t: 0, x: 0, y: 0, hit: false }, { type: 'tick', t: 1000 }, { type: 'up', t: 1100 }]).commands, []);
});

test('a cancelled hold reopens; a cancelled click does not snip', () => {
  assert.deepEqual(run([{ type: 'down', t: 0, x: 0, y: 0, hit: true }, { type: 'tick', t: 400 }, { type: 'cancel' }]).commands, ['close', 'open']);
  assert.deepEqual(run([{ type: 'down', t: 0, x: 0, y: 0, hit: true }, { type: 'cancel' }]).commands, []);
});

const simulate = (blades, ms, rest, dtMs = 10) => { const out = []; for (let t = 0; t < ms; t += dtMs) out.push(blades.step(dtMs / 1000, rest)); return out; };

test('a snip closes within CLOSE_MS, reopens with one small overshoot and settles exactly at rest', () => {
  const rest = 0.3, b = createBlades(rest);
  b.close(true);
  const closing = simulate(b, CLOSE_MS, rest);
  assert.equal(closing.at(-1), 0);
  const opening = simulate(b, OPEN_MS + 20, rest);
  const peak = Math.max(...opening);
  assert.ok(peak > rest && peak < rest * 1.08, `peak ${peak}`);
  assert.equal(b.value, rest);
  assert.equal(b.mode, 'rest');
});

test('a hold stays shut until open() and a release during the close still finishes the cut first', () => {
  const rest = 0.3, b = createBlades(rest);
  b.close();
  simulate(b, 500, rest);
  assert.equal(b.value, 0); assert.equal(b.mode, 'closed');
  b.open(); simulate(b, OPEN_MS + 20, rest);
  assert.equal(b.value, rest);
  const c = createBlades(rest);
  c.close(); simulate(c, 40, rest); c.open();
  assert.equal(c.mode, 'closing');
  simulate(c, CLOSE_MS, rest);
  assert.equal(c.mode, 'opening');
});

test('reduced motion jumps between states with no tween', () => {
  const rest = 0.3, b = createBlades(rest, { reduced: true });
  b.close(true);
  assert.equal(b.value, 0);
  simulate(b, REDUCED_SNIP_MS - 20, rest);
  assert.equal(b.value, 0);
  simulate(b, 40, rest);
  assert.equal(b.value, rest);
});

test('ease-out-back starts at 0 and ends exactly at 1', () => {
  assert.equal(easeOutBack(1), 1);
  assert.ok(Math.abs(easeOutBack(0)) < 1e-12);
});
