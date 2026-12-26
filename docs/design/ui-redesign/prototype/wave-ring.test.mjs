import { test } from 'node:test';
import assert from 'node:assert/strict';
import { waveRadius, wavePath, waveFor, HARMONICS, CALM_HARMONICS, CALM_AMP } from './wave-ring.js';

const radii = (state) => Array.from({ length: 720 }, (_, i) => waveRadius((i / 720) * Math.PI * 2, state));

test('the wave stays a thin band round the circle', () => {
  for (const state of [{ a: waveFor('irritation', 1) }, { a: waveFor(null), b: waveFor('joy', 1), e: 0.5, ripple: 1 }]) {
    const r = radii(state);
    assert.ok(Math.min(...r) > 0.9 && Math.max(...r) < 1.1);
  }
});

test('a stronger mood makes a taller wave', () => {
  const height = (s) => { const r = radii({ a: s }); return Math.max(...r) - Math.min(...r); };
  assert.ok(height(waveFor('joy', 0.9)) > height(waveFor('joy', 0.3)));
});

test('each dimension has its own frequency and no mood is the calm wave', () => {
  assert.equal(new Set(Object.values(HARMONICS)).size, Object.keys(HARMONICS).length);
  assert.deepEqual(waveFor(null, 1), { harmonics: CALM_HARMONICS, amp: CALM_AMP });
  assert.equal(waveFor('sadness', 0.8).harmonics, HARMONICS.sadness);
});

test('the blend starts on the old wave and ends on the new one', () => {
  const a = waveFor('sadness', 0.8), b = waveFor('joy', 0.8);
  assert.deepEqual(radii({ a, b, e: 0 }), radii({ a }));
  assert.deepEqual(radii({ a, b, e: 1 }), radii({ a: b }));
});

test('the path is closed', () => {
  assert.match(wavePath({ a: waveFor('joy', 0.5) }), /^M.*Z$/);
});
