// Procedural blink timing and composition: node --test docs/design/ui-redesign/prototype/
import test from 'node:test';
import assert from 'node:assert/strict';
import { BLINK_ENABLED, BLINK_TIMING, blinkProfile, createBlinker, composeBlink, seededRng } from './blink.js';

const DT = 1 / 120;
const run = (blinker, seconds, canStart = () => true) => {
  const out = [];
  for (let i = 0; i < seconds / DT; i++) out.push(blinker.step(DT, canStart(i * DT)));
  return out;
};
// Start times (s) of each blink: the frame where the weight leaves 0.
const starts = (w) => w.flatMap((v, i) => (v > 0 && (w[i - 1] ?? 0) === 0 ? [i * DT] : []));

test('one blink closes in 70 ms, holds 30 ms, opens by 220 ms', () => {
  assert.equal(blinkProfile(0), 0);
  assert.ok(blinkProfile(0.035) < 0.5, 'ease-in close');
  assert.equal(blinkProfile(0.085), 1);
  assert.ok(blinkProfile(0.16) < 0.75 && blinkProfile(0.16) > 0);
  assert.equal(blinkProfile(0.22), 0);
});

test('blinks are 2.5-6 s apart, apart from the 180 ms double', () => {
  const s = starts(run(createBlinker({ rng: seededRng(7) }), 600));
  const gaps = s.slice(1).map((t, i) => t - s[i]);
  const doubles = gaps.filter((g) => g < 1);
  for (const g of gaps) assert.ok(g < 1 ? Math.abs(g - 0.4) < 0.02 : g >= 2.5 && g <= 6 + 0.25, `gap ${g}`);
  const share = doubles.length / (s.length - doubles.length);
  assert.ok(share > 0.05 && share < 0.3, `double share ${share}`);
});

test('reduced motion keeps blinking but never doubles', () => {
  const s = starts(run(createBlinker({ rng: seededRng(7), reduced: true }), 600));
  assert.ok(s.length > 80);
  assert.ok(s.slice(1).every((t, i) => t - s[i] >= 2.5));
});

test('a paused blinker finishes the running blink and starts no new one', () => {
  const w = run(createBlinker({ rng: () => 0 }), 20, (t) => t < 2.55);
  assert.equal(starts(w).length, 1);
  assert.equal(w.at(-1), 0);
});

test('blink takes the larger of clip and procedural and opens other lid closers out of the way', () => {
  const pose = new Map([['E_Close', 0.2], ['E_Sad', 0.5], ['M_Smile_L', 0.4]]);
  composeBlink(pose, 0.8, undefined, true);
  assert.equal(pose.get('E_Close'), 0.8);
  assert.ok(Math.abs(pose.get('E_Sad') - 0.1) < 1e-9);
  assert.equal(pose.get('M_Smile_L'), 0.4);
  const clipWins = composeBlink(new Map([['E_Close', 0.9]]), 0.3, undefined, true);
  assert.equal(clipWins.get('E_Close'), 0.9);
  const noRig = composeBlink(new Map([['E_Sad', 0.5]]), 1, undefined, true);
  assert.equal(noRig.get('E_Sad'), 0.5);
  assert.equal(BLINK_TIMING.close + BLINK_TIMING.hold + BLINK_TIMING.open, 0.22);
});

test('the gate is off until E_Close is fixed, and then even a clip-keyed E_Close stays at 0', () => {
  assert.equal(BLINK_ENABLED, false);
  const pose = composeBlink(new Map([['E_Close', 0.7], ['E_Sad', 0.4]]), 1);
  assert.equal(pose.get('E_Close'), 0);
  assert.equal(pose.get('E_Sad'), 0.4);
});
