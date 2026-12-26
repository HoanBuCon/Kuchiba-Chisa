// Emotion clip weights and the crossfade tween: node --test docs/design/ui-redesign/prototype/
import test from 'node:test';
import assert from 'node:assert/strict';
import { targetWeights, createTween } from './emotion-blend.js';

const clips = new Set(['idle', 'joy', 'joy_low', 'sadness', 'sadness_low', 'swimsuit__joy']);
const sum = (w) => Object.values(w).reduce((a, b) => a + b, 0);
const calm = { joy: 0.1, sadness: 0, trust: 0, attachment: 0, irritation: 0, shyness: 0, curiosity: 0, comfort: 0 };

test('weights sum to 1 and follow the value continuously', () => {
  for (const v of [0, 0.2, 0.3, 0.5, 0.7, 0.9, 1]) {
    const { weights } = targetWeights({ ...calm, joy: v }, 'default', clips);
    assert.ok(Math.abs(sum(weights) - 1) < 1e-9, `v=${v}`);
  }
  assert.deepEqual(Object.keys(targetWeights({ ...calm, joy: 0.1 }, 'default', clips).weights), ['idle']);
  const mid = targetWeights({ ...calm, joy: 0.7 }, 'default', clips).weights;
  assert.ok(mid.joy_low > 0 && mid.joy > 0 && !mid.idle);
  assert.equal(targetWeights({ ...calm, joy: 0.95 }, 'default', clips).weights.joy, 1);
});

test('outfit-specific clips win when the GLB has them', () => {
  assert.equal(targetWeights({ ...calm, joy: 0.95 }, 'swimsuit', clips).weights.swimsuit__joy, 1);
});

test('the tween eases over its window and retargets from the current mix', () => {
  const tw = createTween();
  tw.retarget({ joy: 1 }, 0.6); tw.step(0.6);
  tw.retarget({ sadness: 1 }, 0.6);
  const half = tw.step(0.3);
  assert.ok(Math.abs(half.joy - 0.5) < 1e-9 && Math.abs(half.sadness - 0.5) < 1e-9);
  tw.retarget({ idle: 1 }, 0.6);
  const start = tw.value();
  assert.ok(Math.abs(start.joy - 0.5) < 1e-9, 'no jump on retarget');
  const end = tw.step(1);
  assert.deepEqual(end, { idle: 1 });
  assert.ok(tw.done());
});
