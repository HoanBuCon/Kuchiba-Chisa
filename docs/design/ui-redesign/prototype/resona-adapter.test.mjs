// RESONA completed-event adapter: node --test docs/design/ui-redesign/prototype/
import test from 'node:test';
import assert from 'node:assert/strict';
import { readTurnEvent, NEUTRAL } from './resona-adapter.js';

const ev = (emotions, extra = {}) => ({ type: 'completed', emotions, emotion_caption: 'x', ...extra });
const base = { joy: 0.2, sadness: 0.1, trust: 0.5, attachment: 0.3, irritation: 0, shyness: 0, curiosity: 0.6, comfort: 0.4 };

test('null emotions (guest, memory off) is neutral', () => {
  assert.equal(readTurnEvent(ev(null)), NEUTRAL);
  assert.equal(readTurnEvent(null), NEUTRAL);
});

test('reads dominant, intensity, attachment and the dimension-group negative rule', () => {
  const r = readTurnEvent(ev(base));
  assert.equal(r.label, 'curiosity'); assert.equal(r.intensity, 0.6); assert.equal(r.attachment, 0.3); assert.equal(r.negative, false);
  assert.equal(readTurnEvent(ev({ ...base, irritation: 0.45 })).negative, true);
});

test('mood_valence wins when present; bad values are clamped', () => {
  assert.equal(readTurnEvent(ev({ ...base, sadness: 0.9 }, { mood_valence: 0.4 })).negative, false);
  assert.equal(readTurnEvent(ev(base, { mood_valence: -0.01 })).negative, true);
  assert.equal(readTurnEvent(ev(base, { mood_valence: 0.1 })).negative, false);
  assert.equal(readTurnEvent(ev({ ...base, sadness: 0.9 }, { mood_valence: null })).negative, true);
  assert.equal('mood_valence' in readTurnEvent(ev(base, { mood_valence: null })).emotions, false);
  assert.equal(readTurnEvent(ev({ ...base, joy: 7, comfort: 'x' })).emotions.joy, 1);
  assert.equal(readTurnEvent(ev({ ...base, comfort: 'x' })).emotions.comfort, 0);
});
