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

// Target "^^" weight for the current emotion: only a joy-dominant state at high joy closes the eyes (joy_low stays open).
export function smileTarget(emotions, label, rules = EYE_RULES) {
  return emotions && label === 'joy' ? band(Number(emotions.joy ?? 0), rules.smileRamp) : 0;
}
