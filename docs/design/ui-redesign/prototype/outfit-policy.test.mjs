// Boundary tests for the outfit policy and clip resolver: node --test docs/design/ui-redesign/prototype/
import test from 'node:test';
import assert from 'node:assert/strict';
import { OUTFIT_POLICY, targetOutfit, selectOutfit, resolveClip, resolveTransition } from './outfit-policy.js';

const calm = { joy: 0.15, sadness: 0, trust: 0.5, attachment: 0, irritation: 0, shyness: 0, curiosity: 0.1, comfort: 0.5 };
const at = (patch) => ({ ...calm, ...patch });
const run = (states, shown = 'default') => states.reduce((m, s) => selectOutfit(s, m), { shown, pending: null, held: 0 }).shown;

test('negative enters at exactly the enter edge, not below', () => {
  assert.equal(targetOutfit(at({ sadness: 0.40 }), 'default'), 'torn');
  assert.equal(targetOutfit(at({ irritation: 0.399 }), 'default'), 'default');
});

test('torn holds inside the hysteresis band and leaves below the exit edge', () => {
  assert.equal(targetOutfit(at({ sadness: 0.30 }), 'torn'), 'torn');
  assert.equal(targetOutfit(at({ sadness: 0.299 }), 'torn'), 'default');
});

test('swimsuit enters at 0.90 and holds down to 0.85', () => {
  assert.equal(targetOutfit(at({ attachment: 0.899 }), 'default'), 'default');
  assert.equal(targetOutfit(at({ attachment: 0.90 }), 'default'), 'swimsuit');
  assert.equal(targetOutfit(at({ attachment: 0.85 }), 'swimsuit'), 'swimsuit');
  assert.equal(targetOutfit(at({ attachment: 0.849 }), 'swimsuit'), 'default');
});

test('negative outranks attachment', () => {
  assert.equal(targetOutfit(at({ attachment: 1, irritation: 0.5 }), 'swimsuit'), 'torn');
});

test('torn shows on the first negative turn', () => {
  assert.equal(run([at({ irritation: 0.7 })]), 'torn');
});

test('leaving torn needs two calm turns', () => {
  assert.equal(run([at({ sadness: 0.1 })], 'torn'), 'torn');
  assert.equal(run([at({ sadness: 0.1 }), at({ sadness: 0.1 })], 'torn'), 'default');
});

test('swimsuit needs two turns at the threshold; a dip resets the count', () => {
  const close = at({ attachment: 0.95 });
  assert.equal(run([close]), 'default');
  assert.equal(run([close, close]), 'swimsuit');
  assert.equal(run([close, at({ attachment: 0.5 }), close]), 'default');
});

test('policy object is frozen so thresholds stay in one place', () => {
  assert.ok(Object.isFrozen(OUTFIT_POLICY) && Object.isFrozen(OUTFIT_POLICY.negative) && Object.isFrozen(OUTFIT_POLICY.swimsuit));
});

test('resolveClip prefers the outfit clip, then the shared clip, then idle', () => {
  const clips = new Set(['idle', 'joy', 'joy_low', 'sadness', 'swimsuit__joy', 'torn__sadness_low']);
  assert.equal(resolveClip('swimsuit', 'joy', 0.8, clips), 'swimsuit__joy');
  assert.equal(resolveClip('default', 'joy', 0.8, clips), 'joy');
  assert.equal(resolveClip('default', 'joy', 0.3, clips), 'joy_low');
  assert.equal(resolveClip('torn', 'sadness', 0.2, clips), 'torn__sadness_low');
  assert.equal(resolveClip('swimsuit', 'joy', 0.3, clips), 'joy_low');
  assert.equal(resolveClip('torn', 'curiosity', 0.9, clips), 'idle');
  assert.equal(resolveClip('torn', null, 0, clips), 'idle');
  assert.equal(resolveClip('torn', 'joy', 0.9, new Set()), null);
});

test('mood_valence is the primary negative test when present: enter < 0, leave at >= 0.05', () => {
  assert.equal(targetOutfit(at({ sadness: 0.9, mood_valence: 0.2 }), 'default'), 'default');
  assert.equal(targetOutfit(at({ mood_valence: -0.01 }), 'default'), 'torn');
  assert.equal(targetOutfit(at({ mood_valence: 0 }), 'default'), 'default');
  assert.equal(targetOutfit(at({ mood_valence: 0.04 }), 'torn'), 'torn');
  assert.equal(targetOutfit(at({ mood_valence: 0.05 }), 'torn'), 'default');
  assert.equal(targetOutfit(at({ sadness: 0.9, mood_valence: null }), 'default'), 'torn', 'null falls back to the dimension rule');
});

test('outfit toggle off: swimsuit never shows, torn still does', () => {
  const off = { followEmotion: false };
  assert.equal(targetOutfit(at({ attachment: 0.99 }), 'default', OUTFIT_POLICY, off), 'default');
  assert.equal(targetOutfit(at({ attachment: 0.99 }), 'swimsuit', OUTFIT_POLICY, off), 'default');
  assert.equal(targetOutfit(at({ sadness: 0.7 }), 'default', OUTFIT_POLICY, off), 'torn');
  const memo = [at({ attachment: 0.95 }), at({ attachment: 0.95 })].reduce((m, s) => selectOutfit(s, m, OUTFIT_POLICY, off), { shown: 'default', pending: null, held: 0 });
  assert.equal(memo.shown, 'default');
});

test('transition resolver prefers the exact pair, then the generic entry, outfit-specific first', () => {
  const clips = new Set(['trans__joy__sadness', 'trans__to_comfort', 'torn__trans__to_comfort']);
  assert.equal(resolveTransition('default', 'joy', 'sadness', clips), 'trans__joy__sadness');
  assert.equal(resolveTransition('default', 'joy', 'comfort', clips), 'trans__to_comfort');
  assert.equal(resolveTransition('torn', 'sadness', 'comfort', clips), 'torn__trans__to_comfort');
  assert.equal(resolveTransition('default', 'joy', 'curiosity', clips), null);
  assert.equal(resolveTransition('default', 'joy', 'joy', clips), null);
  assert.equal(resolveTransition('default', null, 'comfort', clips), 'trans__to_comfort');
});
