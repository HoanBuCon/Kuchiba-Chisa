// Face morph pose bound by name (spec 10.10, tech 2.17): every head mesh is read and written through its own
// morphTargetDictionary, never by index, so meshes whose shape keys are ordered differently stay in step.
// A "morph mesh" here is anything with { morphTargetDictionary, morphTargetInfluences }. Pure, for node --test.

export const EYE_RULES = Object.freeze({
  smile: Object.freeze(['E_Smile_L', 'E_Smile_R']),          // the joy "^^" closed smile, exempt from the cap
  smileRamp: Object.freeze([0.75, 0.95]),                     // joy value over which "^^" ramps from 0 to full
  blink: 'E_Close',                                           // exempt from the cap, faded out while "^^" holds
  blinkSuppress: Object.freeze([0.4, 0.6]),                   // "^^" weight band where blinking fades (centred on 0.5)
  others: Object.freeze(['E_Sad', 'E_Anger', 'E_Insipid', 'E_Stare', 'E_Focus']), // their sum is capped
  othersCap: 0.6,                                             // tears and outfit morphs are not listed, so never capped
});
// Brow shapes are alternatives, not layers: stacking two (joy keys B_Happy 0.8 + B_Cheerful 0.35) inflates the brow.
export const BROW_RULES = Object.freeze({ shapes: Object.freeze(['B_Happy', 'B_Sad', 'B_Anger', 'B_Cheerful', 'B_Flat']), cap: 1 });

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

// Eye and brow safety net. `smile` is the eased "^^" weight; the clips' own smile keys are replaced by it.
export function shapeFace(pose, smile, eyes = EYE_RULES, brows = BROW_RULES) {
  eyes.smile.forEach((n) => { if (pose.has(n)) pose.set(n, smile); });
  if (pose.has(eyes.blink)) pose.set(eyes.blink, pose.get(eyes.blink) * (1 - band(smile, eyes.blinkSuppress)));
  capSum(pose, eyes.others, Math.max(0, Math.min(eyes.othersCap, 1 - smile)));
  capSum(pose, brows.shapes, brows.cap);
  return pose;
}

// Owner gate (2026-12-26): the closed-eye "^^" is off until the 3D agent's rework is approved; flip to true to restore it.
export const CLOSED_SMILE_ENABLED = false;
// While the gate is off, joy keeps the eyes open and relaxed like joy_low: E_Smile never exceeds this.
export const SOFT_SMILE_CAP = 0.35;

// Target "^^" weight for the current emotion: only a joy-dominant state at high joy closes the eyes (joy_low stays open).
export function smileTarget(emotions, label, rules = EYE_RULES, closedSmile = CLOSED_SMILE_ENABLED) {
  const full = emotions && label === 'joy' ? band(Number(emotions.joy ?? 0), rules.smileRamp) : 0;
  return closedSmile ? full : Math.min(full, SOFT_SMILE_CAP);
}

// Expression morphs only one outfit's GLB carries, driven on top of the shared clips (owner-approved 2026-12-26, spec 10.10b).
export const OUTFIT_MORPHS = Object.freeze({
  swimsuit: Object.freeze({ joy: 'swimsuit__star_eyes', shyness: 'swimsuit__blush', sadness: 'swimsuit__tears', curiosity: 'swimsuit__question', irritation: 'swimsuit__sweat' }),
});
// Owner removed the heart eyes (2026-12-26): held at 0 every frame, even if a clip or the GLB's default weights key them.
export const SILENCED_MORPHS = Object.freeze({ swimsuit: Object.freeze(['swimsuit__heart_eyes']) });
const OUTFIT_MORPH_RAMP = Object.freeze([0.5, 0.9]);  // dominant value over which the outfit morph goes from 0 to full

// Only the dominant dimension's outfit morph is on; silenced morphs are always written as 0.
export function applyOutfitMorphs(pose, outfit, emotions, label) {
  for (const morph of SILENCED_MORPHS[outfit] ?? []) pose.set(morph, 0);
  const table = OUTFIT_MORPHS[outfit];
  if (!table || !emotions) return pose;
  const [lo, hi] = OUTFIT_MORPH_RAMP;
  for (const [dim, morph] of Object.entries(table)) pose.set(morph, dim === label ? clamp01((emotions[dim] - lo) / (hi - lo)) : 0);
  return pose;
}
