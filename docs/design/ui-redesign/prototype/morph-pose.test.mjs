// Name-bound face morphs and the eye safety net: node --test docs/design/ui-redesign/prototype/
import test from 'node:test';
import assert from 'node:assert/strict';
import { readPose, writePose, shapeFace, shapeMouth, applyJoyRelax, splitMorphValues, applyOutfitMorphs, OUTFIT_MORPHS } from './morph-pose.js';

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

test('joy never closes the eyes: E_Smile is held at 0 on every outfit and blinking is untouched', () => {
  for (const outfit of ['default', 'torn', 'swimsuit']) {
    const pose = new Map([['E_Smile_L', 1], ['E_Smile_R', 0.85], ['E_Close', 1], ['B_Happy', 0.8]]);
    shapeFace(applyOutfitMorphs(pose, outfit, { joy: 1 }, 'joy'));
    assert.equal(pose.get('E_Smile_L'), 0, outfit);
    assert.equal(pose.get('E_Smile_R'), 0, outfit);
    assert.equal(pose.get('E_Close'), 1, `${outfit}: blink stays procedural`);
    assert.equal(pose.get('B_Happy'), 0.8, `${outfit}: joy still shows in the brows`);
  }
});

test('only the non-joy eye closers are capped; tears are exempt', () => {
  const pose = shapeFace(new Map([['E_Sad', 0.8], ['E_Anger', 0.4], ['swimsuit__tears', 1], ['E_Close', 1]]));
  assert.ok(Math.abs(pose.get('E_Sad') + pose.get('E_Anger') - 0.6) < 1e-9);
  assert.ok(Math.abs(pose.get('E_Sad') / pose.get('E_Anger') - 2) < 1e-9, 'the cap keeps their ratio');
  assert.equal(pose.get('swimsuit__tears'), 1);
  assert.equal(pose.get('E_Close'), 1, 'blink is exempt from the cap');
});

test('stacked brow shapes are held to one full shape', () => {
  const pose = shapeFace(new Map([['B_Happy', 0.8], ['B_Cheerful', 0.35], ['B_Up_Add', 0.8]]));
  assert.ok(Math.abs(pose.get('B_Happy') + pose.get('B_Cheerful') - 1) < 1e-9);
  assert.equal(pose.get('B_Up_Add'), 0.8, 'additive brow offsets are not capped');
});

test('swimsuit heart eyes and wink stay at 0 at full attachment, even when a clip keys them', () => {
  const pose = new Map([['swimsuit__heart_eyes', 0.9], ['swimsuit__wink', 1]]);
  applyOutfitMorphs(pose, 'swimsuit', { attachment: 0.95, joy: 0.6 }, 'attachment');
  assert.equal(pose.get('swimsuit__heart_eyes'), 0);
  assert.equal(pose.get('swimsuit__wink'), 0);
  assert.ok(!Object.values(OUTFIT_MORPHS.swimsuit).includes('swimsuit__heart_eyes'));
  assert.ok(Object.values(OUTFIT_MORPHS.swimsuit).every((m) => pose.get(m) === 0));
});

test('the dominant dimension still drives its swimsuit morph and the rest stay off', () => {
  const pose = applyOutfitMorphs(new Map(), 'swimsuit', { joy: 0.9, shyness: 0.8 }, 'joy');
  assert.equal(pose.get('swimsuit__star_eyes'), 1);
  assert.equal(pose.get('swimsuit__blush'), 0);
  assert.equal(pose.get('swimsuit__heart_eyes'), 0);
});

test('outfits without their own morphs only get the shared silenced eye morphs', () => {
  const pose = applyOutfitMorphs(new Map([['E_Close', 0.4]]), 'default', { joy: 0.9 }, 'joy');
  assert.deepEqual([...pose], [['E_Close', 0.4], ['E_Smile_L', 0], ['E_Smile_R', 0]]);
});

test('E_JoyRelax is a no-op when the rig lacks it', () => {
  const pose = applyJoyRelax(new Map([['E_Close', 0.2]]), { joy: 1 }, 'joy');
  assert.deepEqual([...pose], [['E_Close', 0.2]]);
});

test('E_JoyRelax falls back to a joy ramp over 0.55-0.9 only when joy leads and no clip keys it', () => {
  const at = (joy, label = 'joy') => applyJoyRelax(new Map([['E_JoyRelax', 0]]), { joy }, label).get('E_JoyRelax');
  assert.equal(at(0.5), 0);
  assert.equal(at(0.95), 1);
  assert.ok(at(0.725) > 0.4 && at(0.725) < 0.6);
  assert.equal(at(1, 'attachment'), 0);
  assert.equal(applyJoyRelax(new Map([['E_JoyRelax', 0.3]]), { joy: 1 }, 'joy').get('E_JoyRelax'), 0.3, 'a clip key wins');
});

test('E_JoyRelax shares the 0.6 eye-closer budget', () => {
  const pose = shapeFace(applyJoyRelax(new Map([['E_JoyRelax', 0], ['E_Sad', 0.4], ['E_Close', 1]]), { joy: 1 }, 'joy'));
  assert.ok(Math.abs(pose.get('E_JoyRelax') + pose.get('E_Sad') - 0.6) < 1e-9);
  assert.equal(pose.get('E_Close'), 1);
});

const mouth = () => new Map([['M_Smile_L', 0.5], ['M_Smile_R', 0.5], ['M_Ennui_L', 0], ['M_Ennui_R', 0], ['M_Anger', 0]]);

test('sadness fades the clip smile out and adds a light ennui mouth', () => {
  const pose = shapeMouth(mouth(), { sadness: 0.8, joy: 0.1 });
  assert.equal(pose.get('M_Smile_L'), 0);
  assert.ok(Math.abs(pose.get('M_Ennui_L') - 0.35) < 1e-9 && pose.get('M_Ennui_R') === pose.get('M_Ennui_L'));
  assert.equal(pose.get('M_Anger'), 0);
  const mild = shapeMouth(mouth(), { sadness: 0.425 });
  assert.ok(mild.get('M_Smile_L') > 0.2 && mild.get('M_Smile_L') < 0.3, 'half-way through the fade');
});

test('irritation fades the smile and adds a light anger mouth', () => {
  const pose = shapeMouth(mouth(), { irritation: 0.9 });
  assert.equal(pose.get('M_Smile_R'), 0);
  assert.ok(Math.abs(pose.get('M_Anger') - 0.25) < 1e-9);
  assert.equal(pose.get('M_Ennui_L'), 0);
});

test('positive states keep the clip mouth unchanged', () => {
  for (const emotions of [{ joy: 0.9 }, { trust: 0.8 }, { comfort: 0.8, sadness: 0.1 }, { attachment: 0.95, irritation: 0.05 }]) {
    assert.deepEqual([...shapeMouth(mouth(), emotions)], [...mouth()]);
  }
});

test('smile and negative mouth shapes never sum past 1', () => {
  const pose = shapeMouth(new Map([['M_Smile_L', 1], ['M_Ennui_L', 0.6]]), { sadness: 0.3 });
  assert.ok(pose.get('M_Smile_L') + pose.get('M_Ennui_L') <= 1 + 1e-9);
});

test('the mouth layer leaves rigs without those keys untouched', () => {
  assert.deepEqual([...shapeMouth(new Map([['E_Close', 0.5]]), { sadness: 1 })], [['E_Close', 0.5]]);
});
