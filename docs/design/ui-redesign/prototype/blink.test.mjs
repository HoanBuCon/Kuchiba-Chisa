// Procedural blink timing and composition: node --test docs/design/ui-redesign/prototype/
import test from 'node:test';
import assert from 'node:assert/strict';
import { BLINK_ENABLED, BLINK_TIMING, blinkProfile, blinkMorphs, createBlinker, composeBlink, seededRng, smoothstep } from './blink.js';

const DT = 1 / 120;
const HOLD = 0.133;
const close = (a, b, eps = 1e-9) => Math.abs(a - b) < eps;
const run = (blinker, seconds, canStart = () => true) => {
  const out = [];
  for (let i = 0; i < seconds / DT; i++) out.push(blinker.step(DT, canStart(i * DT)));
  return out;
};
const weights = (states) => states.map((s) => s.weight);
// Start times (s) of each blink: the frame where the weight leaves 0.
const starts = (w) => w.flatMap((v, i) => (v > 0 && (w[i - 1] ?? 0) === 0 ? [i * DT] : []));

test('one blink closes in 100 ms ease-in, holds, and opens ease-out by 267 ms', () => {
  assert.deepEqual(blinkProfile(0, HOLD), { weight: 0, opening: false });
  const closing = blinkProfile(0.05, HOLD);
  assert.ok(closing.weight < 0.5 && !closing.opening, 'ease-in close');
  assert.deepEqual(blinkProfile(0.1 + HOLD / 2, HOLD), { weight: 1, opening: false });
  const opening = blinkProfile(0.1 + HOLD + 0.02, HOLD);
  assert.ok(opening.opening && opening.weight < 1 && opening.weight > 0.6);
  assert.ok(blinkProfile(0.1 + HOLD + 0.15, HOLD).weight < 0.1, 'over 90 % open by 150 ms');
  assert.equal(blinkProfile(0.1 + HOLD + 0.267, HOLD).weight, 0);
});

test('E_CloseHide only near full shut; E_CloseReopen only while reopening', () => {
  assert.deepEqual(blinkMorphs({ weight: 0, opening: false }), { close: 0, hide: 0, reopen: 0 });
  assert.equal(blinkMorphs({ weight: 0.8, opening: false }).hide, 0);
  assert.equal(blinkMorphs({ weight: 1, opening: false }).hide, 1);
  assert.ok(close(blinkMorphs({ weight: 0.9, opening: true }).hide, smoothstep(0.8, 1, 0.9)));
  for (const w of [0.2, 0.5, 0.7, 1]) assert.equal(blinkMorphs({ weight: w, opening: false }).reopen, 0, `closing ${w}`);
  assert.equal(blinkMorphs({ weight: 0.9, opening: true }).reopen, 0, 'faded out near shut');
  assert.equal(blinkMorphs({ weight: 0.45, opening: true }).reopen, 0.9);
  assert.ok(close(blinkMorphs({ weight: 0.6, opening: true }).reopen, 1 - smoothstep(0.45, 0.8, 0.6)));
  assert.ok(close(blinkMorphs({ weight: 0.2, opening: true }).reopen, 0.4));
});

test('hold is jittered between 100 and 167 ms per blink', () => {
  const holds = [];
  let shut = 0;
  for (const s of run(createBlinker({ rng: seededRng(3) }), 300)) {
    if (s.weight === 1) shut += DT;
    else if (shut) { holds.push(shut); shut = 0; }
  }
  assert.ok(holds.length > 40);
  for (const h of holds) assert.ok(h >= BLINK_TIMING.hold[0] - 2 * DT && h <= BLINK_TIMING.hold[1] + 2 * DT, `hold ${h}`);
  assert.ok(Math.max(...holds) - Math.min(...holds) > 0.04, 'holds vary');
});

test('blinks are 2.5-6 s apart, apart from the double', () => {
  const s = starts(weights(run(createBlinker({ rng: seededRng(7) }), 600)));
  const gaps = s.slice(1).map((t, i) => t - s[i]);
  const doubles = gaps.filter((g) => g < 1);
  const longest = BLINK_TIMING.close + BLINK_TIMING.hold[1] + BLINK_TIMING.open;
  for (const g of gaps) assert.ok(g < 1 ? g >= 0.64 && g <= longest + BLINK_TIMING.doubleGap + 0.02 : g >= 2.5 && g <= 6 + longest, `gap ${g}`);
  const share = doubles.length / (s.length - doubles.length);
  assert.ok(share > 0.05 && share < 0.3, `double share ${share}`);
});

test('reduced motion keeps blinking but never doubles', () => {
  const s = starts(weights(run(createBlinker({ rng: seededRng(7), reduced: true }), 600)));
  assert.ok(s.length > 80);
  assert.ok(s.slice(1).every((t, i) => t - s[i] >= 2.5));
});

test('a paused blinker finishes the running blink and starts no new one', () => {
  const w = weights(run(createBlinker({ rng: () => 0 }), 20, (t) => t < 2.55));
  assert.equal(starts(w).length, 1);
  assert.equal(w.at(-1), 0);
});

test('composeBlink writes E_Close and its helpers and opens other lid closers out of the way', () => {
  const pose = new Map([['E_Close', 0], ['E_CloseHide', 0], ['E_CloseReopen', 0], ['E_Sad', 0.5], ['E_JoyRelax', 0.6],
    ['B_Sad', 0.7], ['M_Smile_L', 0.4]]);
  composeBlink(pose, { weight: 0.5, opening: true });
  assert.equal(pose.get('E_Close'), 0.5);
  assert.equal(pose.get('E_CloseHide'), 0);
  assert.ok(close(pose.get('E_CloseReopen'), 1 - smoothstep(0.45, 0.8, 0.5)));
  assert.ok(close(pose.get('E_Sad'), 0.25));
  assert.ok(close(pose.get('E_JoyRelax'), 0.3));
  assert.equal(pose.get('B_Sad'), 0.7, 'brows untouched');
  assert.equal(pose.get('M_Smile_L'), 0.4);
  const shut = composeBlink(new Map([['E_Close', 0], ['E_CloseHide', 0], ['E_Anger', 0.4]]), { weight: 1, opening: false });
  assert.equal(shut.get('E_CloseHide'), 1);
  assert.equal(shut.get('E_Anger'), 0);
  assert.equal(shut.has('E_CloseReopen'), false, 'a rig without the helper is not given one');
  const noRig = composeBlink(new Map([['E_Sad', 0.5]]), { weight: 1, opening: false });
  assert.equal(noRig.get('E_Sad'), 0.5);
});

test('the blink is on and open between blinks', () => {
  assert.equal(BLINK_ENABLED, true);
  const pose = composeBlink(new Map([['E_Close', 0], ['E_CloseHide', 0], ['E_Sad', 0.4]]), createBlinker().step(DT));
  assert.equal(pose.get('E_Close'), 0);
  assert.equal(pose.get('E_Sad'), 0.4);
});
