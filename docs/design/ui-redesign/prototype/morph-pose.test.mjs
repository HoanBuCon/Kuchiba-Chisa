// Name-bound face morphs and the eye safety net: node --test docs/design/ui-redesign/prototype/
import test from 'node:test';
import assert from 'node:assert/strict';
import { readPose, writePose, shapeFace, smileTarget, splitMorphValues, applyOutfitMorphs, OUTFIT_MORPHS, EYE_RULES, SOFT_SMILE_CAP } from './morph-pose.js';

const mesh = (names) => ({
  morphTargetDictionary: Object.fromEntries(names.map((n, i) => [n, i])),
  morphTargetInfluences: new Array(names.length).fill(0),
});
const get = (m, n) => m.morphTargetInfluences[m.morphTargetDictionary[n]];
const set = (m, n, v) => { m.morphTargetInfluences[m.morphTargetDictionary[n]] = v; };

test('two meshes with different key orders get the same pose by name', () => {
  const face = mesh(['E_Close', 'E_Smile_L', 'M_Smile_L', 'B_Happy']);
  const lashes = mesh(['B_Happy', 'lash_only', 'E_Smile_L', 'E_Close']);
  set(face, 'E_Close', 0.3); set(face, 'E_Smile_L', 0.8); set(face, 'M_Smile_L', 1); set(face, 'B_Happy', 0.5);
  set(lashes, 'lash_only', 0.42);
  const pose = readPose([face]);
  writePose(lashes, pose);
  assert.equal(get(lashes, 'E_Close'), 0.3);
  assert.equal(get(lashes, 'E_Smile_L'), 0.8);
  assert.equal(get(lashes, 'B_Happy'), 0.5);
  assert.equal(get(lashes, 'lash_only'), 0.42, 'a key the pose does not carry is left alone');
  assert.equal(lashes.morphTargetInfluences.length, 4, 'a name the mesh lacks (M_Smile_L) is never written');
});

test('the pose does not depend on driver order', () => {
  const a = mesh(['E_Close', 'E_Sad']), b = mesh(['E_Sad', 'E_Close']);
  set(a, 'E_Sad', 0.4); set(b, 'E_Close', 0.7);
  assert.deepEqual([...readPose([a, b])].sort(), [...readPose([b, a])].sort());
});

test('a weights track splits into named tracks in the mesh order, zero keys dropped', () => {
  const tracks = splitMorphValues(new Float32Array([0, 1, 0, 0, 0.5, 0]), ['E_Close', 'E_Smile_L', 'B_Sad']);
  assert.deepEqual(tracks.map((t) => t.name), ['E_Smile_L']);
  assert.deepEqual([...tracks[0].values], [1, 0.5]);
});

test('the "^^" smile replaces clip smile keys and suppresses blinking above 0.5', () => {
  const pose = new Map([['E_Smile_L', 0.85], ['E_Smile_R', 0.85], ['E_Close', 1]]);
  shapeFace(pose, 1);
  assert.equal(pose.get('E_Smile_L'), 1);
  assert.equal(pose.get('E_Close'), 0);
  const open = shapeFace(new Map([['E_Smile_L', 0.25], ['E_Close', 1]]), 0);
  assert.equal(open.get('E_Smile_L'), 0, 'below the ramp the eyes stay open');
  assert.equal(open.get('E_Close'), 1, 'blink is exempt from the cap');
});

test('only the non-joy eye closers are capped; tears are exempt', () => {
  const pose = shapeFace(new Map([['E_Sad', 0.8], ['E_Anger', 0.4], ['swimsuit__tears', 1], ['E_Close', 1]]), 0);
  assert.ok(Math.abs(pose.get('E_Sad') + pose.get('E_Anger') - 0.6) < 1e-9);
  assert.ok(Math.abs(pose.get('E_Sad') / pose.get('E_Anger') - 2) < 1e-9, 'the cap keeps their ratio');
  assert.equal(pose.get('swimsuit__tears'), 1);
  const smiling = shapeFace(new Map([['E_Smile_L', 0], ['E_Sad', 0.5]]), 0.9);
  assert.ok(smiling.get('E_Sad') <= 0.1 + 1e-9, 'the cap shrinks as "^^" closes the eye');
});

test('stacked brow shapes are held to one full shape', () => {
  const pose = shapeFace(new Map([['B_Happy', 0.8], ['B_Cheerful', 0.35], ['B_Up_Add', 0.8]]), 0);
  assert.ok(Math.abs(pose.get('B_Happy') + pose.get('B_Cheerful') - 1) < 1e-9);
  assert.equal(pose.get('B_Up_Add'), 0.8, 'additive brow offsets are not capped');
});

test('"^^" ramps over joy 0.75-0.95 and only when joy leads', () => {
  assert.equal(smileTarget({ joy: 0.7 }, 'joy', EYE_RULES, true), 0);
  assert.equal(smileTarget({ joy: 0.95 }, 'joy', EYE_RULES, true), 1);
  assert.ok(smileTarget({ joy: 0.85 }, 'joy', EYE_RULES, true) > 0.4 && smileTarget({ joy: 0.85 }, 'joy', EYE_RULES, true) < 0.6);
  assert.equal(smileTarget({ joy: 1 }, 'attachment'), 0);
  assert.equal(smileTarget(null, 'joy'), 0);
});

test('swimsuit heart eyes stay at 0 at full attachment, even when a clip keys them', () => {
  const pose = new Map([['swimsuit__heart_eyes', 0.9]]);
  applyOutfitMorphs(pose, 'swimsuit', { attachment: 0.95, joy: 0.6 }, 'attachment');
  assert.equal(pose.get('swimsuit__heart_eyes'), 0);
  assert.ok(!Object.values(OUTFIT_MORPHS.swimsuit).includes('swimsuit__heart_eyes'));
  assert.ok(Object.values(OUTFIT_MORPHS.swimsuit).every((m) => pose.get(m) === 0));
});

test('the dominant dimension still drives its swimsuit morph and the rest stay off', () => {
  const pose = applyOutfitMorphs(new Map(), 'swimsuit', { joy: 0.9, shyness: 0.8 }, 'joy');
  assert.equal(pose.get('swimsuit__star_eyes'), 1);
  assert.equal(pose.get('swimsuit__blush'), 0);
  assert.equal(pose.get('swimsuit__heart_eyes'), 0);
});

test('outfits without their own morphs are left untouched', () => {
  const pose = applyOutfitMorphs(new Map([['E_Close', 0.4]]), 'default', { joy: 0.9 }, 'joy');
  assert.deepEqual([...pose], [['E_Close', 0.4]]);
});

test('with the closed smile gated off, full joy keeps the eyes open (E_Smile at most the soft cap)', () => {
  assert.equal(SOFT_SMILE_CAP, 0.35);
  assert.equal(smileTarget({ joy: 1 }, 'joy'), SOFT_SMILE_CAP);
  assert.ok(smileTarget({ joy: 0.8 }, 'joy') <= SOFT_SMILE_CAP);
  const pose = shapeFace(new Map([['E_Smile_L', 1], ['E_Smile_R', 1], ['E_Close', 1]]), smileTarget({ joy: 1 }, 'joy'));
  assert.ok(pose.get('E_Smile_L') <= SOFT_SMILE_CAP && pose.get('E_Smile_R') <= SOFT_SMILE_CAP);
  assert.equal(pose.get('E_Close'), 1);  // below the blink-suppress band, so blinking stays alive
});
