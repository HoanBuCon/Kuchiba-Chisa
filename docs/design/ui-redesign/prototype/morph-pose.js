// Face morph pose bound by name (spec 10.10, tech 2.17): every head mesh is read and written through its own
// morphTargetDictionary, never by index, so meshes whose shape keys are ordered differently stay in step.
// A "morph mesh" here is anything with { morphTargetDictionary, morphTargetInfluences }. Pure, for node --test.

export const EYE_RULES = Object.freeze({
  blink: 'E_Close',                                           // procedural blink, never capped
  blinkHide: 'E_CloseHide',                                   // v6 helper: hides the eyeball near full shut
  blinkReopen: 'E_CloseReopen',                               // v6 helper: reopening lid shape
  joyRelax: 'E_JoyRelax',                                     // native relaxed upper lid for joy, once the rig has it
  joyRelaxRamp: Object.freeze([0.55, 0.9]),                   // joy value over which the fallback relax goes 0 to full
  others: Object.freeze(['E_Sad', 'E_Anger', 'E_Insipid', 'E_Stare', 'E_Focus', 'E_JoyRelax']), // their sum is capped
  othersCap: 0.6,                                             // tears and outfit morphs are not listed, so never capped
});
// Brow shapes are alternatives, not layers: stacking two (joy keys B_Happy 0.8 + B_Cheerful 0.35) inflates the brow.
export const BROW_RULES = Object.freeze({ shapes: Object.freeze(['B_Happy', 'B_Sad', 'B_Anger', 'B_Cheerful', 'B_Flat']), cap: 1 });

// The clips hold M_Smile near 0.5 in every state, so sad and irritated faces still smiled (owner, 2026-12-26): the
// renderer fades the smile out under negative emotions and adds a light native negative mouth. Kept subtle on purpose.
export const MOUTH_RULES = Object.freeze({
  smile: Object.freeze(['M_Smile_L', 'M_Smile_R']),
  smileFade: Object.freeze([0.25, 0.6]),                      // max(sadness, irritation) over which the smile fades out
  negative: Object.freeze([
    Object.freeze({ dim: 'sadness', shapes: Object.freeze(['M_Ennui_L', 'M_Ennui_R']), peak: 0.35, ramp: Object.freeze([0.3, 0.8]) }),
    Object.freeze({ dim: 'irritation', shapes: Object.freeze(['M_Anger']), peak: 0.25, ramp: Object.freeze([0.3, 0.8]) }),
  ]),
});

const clamp01 = (v) => Math.min(1, Math.max(0, v));
export const band = (v, [a, b]) => { const t = clamp01((v - a) / (b - a)); return t * t * (3 - 2 * t); };

// Splits a glTF weights track (stride = target count, in the mesh's own order) into one track per name; all-zero keys drop.
export function splitMorphValues(values, names) {
  const n = names.length, frames = values.length / n, out = [];
  names.forEach((name, k) => {
    const v = new Float32Array(frames);
    let any = false;
    for (let f = 0; f < frames; f += 1) { v[f] = values[f * n + k]; any ||= Math.abs(v[f]) > 1e-6; }
    if (any) out.push({ name, values: v });
  });
  return out;
}

// Name -> weight, read from the meshes the clips drive; the max over drivers keeps it independent of mesh order.
export function readPose(drivers) {
  const pose = new Map();
  for (const m of drivers) {
    for (const [name, i] of Object.entries(m.morphTargetDictionary)) {
      pose.set(name, Math.max(pose.get(name) ?? 0, m.morphTargetInfluences[i] ?? 0));
    }
  }
  return pose;
}

// Writes only the names the mesh owns; anything else in the pose is ignored for that mesh.
export function writePose(mesh, pose) {
  const dict = mesh.morphTargetDictionary, inf = mesh.morphTargetInfluences;
  for (const [name, v] of pose) { const i = dict[name]; if (i !== undefined) inf[i] = v; }
}

function capSum(pose, names, cap) {
  const present = names.filter((n) => pose.has(n));
  const sum = present.reduce((a, n) => a + pose.get(n), 0);
  if (sum > cap) present.forEach((n) => pose.set(n, pose.get(n) * (cap / sum)));
}

// Joy relaxes the upper lid only through E_JoyRelax: the clip's key wins, else a joy ramp; a no-op on meshes without it.
export function applyJoyRelax(pose, emotions, label, eyes = EYE_RULES) {
  if (!pose.has(eyes.joyRelax) || pose.get(eyes.joyRelax) > 0) return pose;
  const joy = emotions && label === 'joy' ? Number(emotions.joy ?? 0) : 0;
  pose.set(eyes.joyRelax, band(joy, eyes.joyRelaxRamp));
  return pose;
}

const groupMax = (pose, names) => names.reduce((m, n) => Math.max(m, pose.get(n) ?? 0), 0);
const scaleAll = (pose, names, k) => names.forEach((n) => { if (pose.has(n)) pose.set(n, pose.get(n) * k); });

// Mouth layer: negative emotions fade the smile and add a light negative shape; smile and negative weights sum to <= 1.
// Only names the rig has are touched, so a mesh without these keys is left as it is.
export function shapeMouth(pose, emotions, rules = MOUTH_RULES) {
  if (!emotions) return pose;
  const value = (dim) => Number(emotions[dim] ?? 0);
  const negativeLead = Math.max(...rules.negative.map((r) => value(r.dim)));
  scaleAll(pose, rules.smile, 1 - band(negativeLead, rules.smileFade));
  for (const r of rules.negative) {
    const target = r.peak * band(value(r.dim), r.ramp);
    r.shapes.forEach((n) => { if (pose.has(n)) pose.set(n, Math.max(pose.get(n), target)); });
  }
  const negativeNames = rules.negative.flatMap((r) => r.shapes);
  const sum = groupMax(pose, rules.smile) + groupMax(pose, negativeNames);
  if (sum > 1) scaleAll(pose, [...rules.smile, ...negativeNames], 1 / sum);
  return pose;
}

// Eye and brow safety net: caps stacked eye closers and stacked brow shapes.
export function shapeFace(pose, eyes = EYE_RULES, brows = BROW_RULES) {
  capSum(pose, eyes.others, eyes.othersCap);
  capSum(pose, brows.shapes, brows.cap);
  return pose;
}

// Expression morphs only one outfit's GLB carries, driven on top of the shared clips (owner-approved 2026-12-26, spec 10.10b).
export const OUTFIT_MORPHS = Object.freeze({
  swimsuit: Object.freeze({ joy: 'swimsuit__star_eyes', shyness: 'swimsuit__blush', sadness: 'swimsuit__tears', curiosity: 'swimsuit__question', irritation: 'swimsuit__sweat' }),
});
// Owner (2026-12-26): joy keeps open eyes like every emotion, and the swimsuit has no heart eyes or wink. Held at 0 every
// frame, even when a clip or the GLB's default weights key them; `all` applies to every outfit.
export const SILENCED_MORPHS = Object.freeze({
  all: Object.freeze(['E_Smile_L', 'E_Smile_R']),
  swimsuit: Object.freeze(['swimsuit__heart_eyes', 'swimsuit__wink']),
});
const OUTFIT_MORPH_RAMP = Object.freeze([0.5, 0.9]);  // dominant value over which the outfit morph goes from 0 to full

// Only the dominant dimension's outfit morph is on; silenced morphs are always written as 0.
export function applyOutfitMorphs(pose, outfit, emotions, label) {
  for (const morph of [...SILENCED_MORPHS.all, ...(SILENCED_MORPHS[outfit] ?? [])]) pose.set(morph, 0);
  const table = OUTFIT_MORPHS[outfit];
  if (!table || !emotions) return pose;
  const [lo, hi] = OUTFIT_MORPH_RAMP;
  for (const [dim, morph] of Object.entries(table)) pose.set(morph, dim === label ? clamp01((emotions[dim] - lo) / (hi - lo)) : 0);
  return pose;
}
