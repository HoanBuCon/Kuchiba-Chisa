// Whole-clip pose selection and the clip crossfade: node --test docs/design/ui-redesign/prototype/
import test from 'node:test';
import assert from 'node:assert/strict';
import { selectPose, tierFor, createCrossfade, TIER_EDGES, HYSTERESIS, CROSSFADE_S } from './pose-select.js';

const clips = new Set(['idle', 'joy', 'joy_low', 'sadness', 'sadness_low', 'trust_low', 'trust', 'swimsuit__joy']);
const calm = { joy: 0.1, sadness: 0, trust: 0, attachment: 0, irritation: 0, shyness: 0, curiosity: 0, comfort: 0 };
const sum = (w) => Object.values(w).reduce((a, b) => a + b, 0);
const [LOW, FULL] = TIER_EDGES;

test('each intensity band picks exactly one whole clip', () => {
  assert.equal(selectPose({ ...calm, joy: LOW - 0.01 }, 'default', clips).clip, 'idle');
  assert.equal(selectPose({ ...calm, joy: LOW }, 'default', clips).clip, 'joy_low');
  assert.equal(selectPose({ ...calm, joy: FULL - 0.01 }, 'default', clips).clip, 'joy_low');
  assert.equal(selectPose({ ...calm, joy: FULL }, 'default', clips).clip, 'joy');
  assert.equal(selectPose({ ...calm, joy: 0.85 }, 'default', clips).clip, 'joy');
});

test('no emotion state is idle, outfit clips win, missing clips fall back', () => {
  assert.deepEqual(selectPose(null, 'default', clips), { label: null, tier: 0, clip: 'idle' });
  assert.equal(selectPose({ ...calm, joy: 0.9 }, 'swimsuit', clips).clip, 'swimsuit__joy');
  assert.equal(selectPose({ ...calm, curiosity: 0.9 }, 'default', clips).clip, 'idle');
});

test('a value near an edge does not flip-flop between tiers', () => {
  assert.equal(tierFor(FULL - HYSTERESIS / 2, 2), 2, 'stays full inside the band');
  assert.equal(tierFor(FULL - HYSTERESIS - 0.01, 2), 1, 'drops past the band');
  assert.equal(tierFor(FULL - 0.01, 1), 1, 'rises only at the edge');
  assert.equal(tierFor(LOW - HYSTERESIS - 0.01, 2), 0, 'a big fall skips tiers');
  let pick = selectPose({ ...calm, joy: FULL }, 'default', clips);
  for (const v of [FULL - 0.02, FULL + 0.01, FULL - 0.03]) {
    pick = selectPose({ ...calm, joy: v }, 'default', clips, pick);
    assert.equal(pick.clip, 'joy', `v=${v}`);
  }
});

test('the shown label holds until another dimension clearly leads', () => {
  let pick = selectPose({ ...calm, joy: 0.6, trust: 0.5 }, 'default', clips);
  assert.equal(pick.label, 'joy');
  pick = selectPose({ ...calm, joy: 0.6, trust: 0.63 }, 'default', clips, pick);
  assert.equal(pick.label, 'joy');
  pick = selectPose({ ...calm, joy: 0.6, trust: 0.7 }, 'default', clips, pick);
  assert.deepEqual([pick.label, pick.clip], ['trust', 'trust']);
});

test('the crossfade eases from the shown clip to one clip and ends whole', () => {
  const fade = createCrossfade('idle');
  assert.deepEqual(fade.weights(), { idle: 1 });
  assert.ok(fade.play('joy'));
  assert.equal(fade.play('joy'), false, 'same target is not restarted');
  const half = fade.step(CROSSFADE_S / 2);
  assert.ok(Math.abs(half.idle - 0.5) < 1e-9 && Math.abs(half.joy - 0.5) < 1e-9);
  assert.equal(fade.progress(), 0.5);
  const early = createCrossfade('idle'); early.play('joy');
  assert.ok(early.step(CROSSFADE_S / 10).joy < 0.1, 'eased, not linear');
  assert.deepEqual(fade.step(CROSSFADE_S), { joy: 1 });
  assert.ok(fade.done());
});

test('retargeting mid-fade starts from the shown mix and never pops', () => {
  const fade = createCrossfade('idle');
  fade.play('joy'); fade.step(CROSSFADE_S / 2);
  const before = fade.weights();
  fade.play('idle');
  assert.deepEqual(fade.weights(), before, 'no jump on retarget, even back to a clip on its way out');
  for (let i = 0; i < 5; i += 1) assert.ok(Math.abs(sum(fade.step(CROSSFADE_S / 5)) - 1) < 1e-3);
  assert.deepEqual(fade.weights(), { idle: 1 });
});
