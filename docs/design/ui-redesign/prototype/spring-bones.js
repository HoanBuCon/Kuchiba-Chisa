// Spring-bone integrator in the VRM SpringBone style (spec 10.10c, tech 2.17): verlet tail per joint, stiffness back
// to the animated pose, gravity, wind, sphere and capsule colliders, a clamped swing angle. No three.js, for node --test;
// spring-rig.js maps it onto the skeleton. Vectors are Float64Array(3) and every step works in place.

export const STEP_S = 1 / 60;          // fixed timestep, independent of the display rate
export const SUBSTEPS = 2;             // integration passes per step, so a fast drag cannot tunnel through a collider
export const RESET_DT_S = 0.1;         // a frame gap longer than this (tab refocus, debugger) snaps the chains to rest
export const MAX_STEPS = 4;
const COLLIDE_PASSES = 2;            // a slow frame catches up at most this many steps, then drops the remainder
// Forces are relative to the bone length, so one parameter set works at any model scale.
export const SPRING_DEFAULTS = Object.freeze({
  stiffness: 4, drag: 0.4, gravity: 1, gravityDir: Object.freeze([0, -1, 0]), hitRadius: 0.02, maxAngleDeg: 8, wind: 1,
  fixedRoots: 1,   // leading bones that follow the clip only: a strand never pivots at the scalp
});
export const WIND = Object.freeze({ amplitude: 0.12, dir: Object.freeze([0.6, 0, 0.8]) }); // a faint idle breeze

export const vec = (x = 0, y = 0, z = 0) => Float64Array.of(x, y, z);
const sub = (o, a, b) => { o[0] = a[0] - b[0]; o[1] = a[1] - b[1]; o[2] = a[2] - b[2]; return o; };
const addScaled = (o, a, k) => { o[0] += a[0] * k; o[1] += a[1] * k; o[2] += a[2] * k; return o; };
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const len = (a) => Math.hypot(a[0], a[1], a[2]);
const copy = (o, a) => { o[0] = a[0]; o[1] = a[1]; o[2] = a[2]; return o; };

// Parses the sidecar or glTF-extras spec; returns null when there is nothing to simulate.
export function parseSpringSpec(raw) {
  const chains = raw?.chains ?? raw?.springs;
  if (!Array.isArray(chains) || !chains.length) return null;
  const colliders = (raw.colliders ?? []).filter((c) => c && c.bone && c.radius > 0).map((c) => ({
    name: c.name ?? c.bone, bone: c.bone, shape: c.tail ? 'capsule' : 'sphere',
    offset: c.offset ?? [0, 0, 0], tail: c.tail ?? null, radius: c.radius,
  }));
  const parsed = chains.filter((c) => (Array.isArray(c.bones) && c.bones.length) || c.root).map((c, i) => ({
    ...SPRING_DEFAULTS, ...c, name: c.name ?? `chain_${i}`, bones: c.bones ?? null, root: c.root ?? null,
    colliders: c.colliders ?? colliders.map((k) => k.name), essential: !!c.essential,
  }));
  return parsed.length ? { colliders, chains: parsed } : null;
}

// Tail offset of a chain's end bone from the sidecar's bone-local rest axis, as long as the segment leading into it.
export function endOffset(restAxis, segmentLength) {
  const l = restAxis ? len(restAxis) : 0;
  if (!(l > 0) || !(segmentLength > 0)) return null;
  return restAxis.map((v) => (v / l) * segmentLength);
}

// High and standard tiers run every chain; the weak tier keeps only chains marked essential (none by default).
export function chainsForTier(spec, tier) {
  if (!spec) return [];
  return tier === 'low' ? spec.chains.filter((c) => c.essential) : spec.chains;
}

// Fixed-step clock: returns how many steps to run this frame and whether the chains must snap to rest first.
export function createClock() {
  let acc = 0;
  return {
    advance(dt) {
      if (!(dt >= 0) || dt > RESET_DT_S) { acc = 0; return { steps: 0, reset: true }; }
      acc += dt;
      const steps = Math.min(MAX_STEPS, Math.floor(acc / STEP_S));
      acc = steps === MAX_STEPS ? 0 : acc - steps * STEP_S;
      return { steps, reset: false };
    },
  };
}

// A faint breeze that never repeats exactly; zero-mean, so at rest the strands sway about the clip pose, never off it.
export function idleWind(t, out = vec()) {
  const k = WIND.amplitude * (0.6 * Math.sin(t * 0.9) + 0.4 * Math.sin(t * 2.3 + 1.1));
  out[0] = WIND.dir[0] * k; out[1] = WIND.dir[1] * k; out[2] = WIND.dir[2] * k;
  return out;
}

export function createJoint(head, restDir, length) {
  const tail = vec(); copy(tail, head); addScaled(tail, restDir, length);
  return { tail, prev: Float64Array.from(tail), length };
}

export function resetJoint(joint, head, restDir) {
  copy(joint.tail, head); addScaled(joint.tail, restDir, joint.length); copy(joint.prev, joint.tail);
}

const tmp = { d: vec(), next: vec(), p: vec(), ab: vec() };

function pushOut(tail, point, reach) {
  const d = sub(tmp.d, tail, point), l = len(d);
  if (l >= reach) return;
  if (l < 1e-9) { tail[1] += reach; return; }
  copy(tail, point); addScaled(tail, d, reach / l);
}

// Moves `tail` out of a world-space collider { shape, center, a, b, radius } grown by the joint's hit radius.
export function collide(tail, c, hitRadius) {
  const reach = c.radius + hitRadius;
  if (c.shape === 'sphere') { pushOut(tail, c.center, reach); return; }
  const ab = sub(tmp.ab, c.b, c.a), l2 = dot(ab, ab);
  const t = l2 > 0 ? Math.min(1, Math.max(0, (dot(sub(tmp.p, tail, c.a), ab)) / l2)) : 0;
  copy(tmp.p, c.a); addScaled(tmp.p, ab, t);
  pushOut(tail, tmp.p, reach);
}

// Keeps the swing within maxAngle of the rest direction; `dir` is unit length on entry and exit.
function clampAngle(dir, restDir, maxAngle) {
  const c = dot(dir, restDir);
  if (c >= Math.cos(maxAngle)) return;
  const perp = addScaled(copy(tmp.p, dir), restDir, -c), pl = len(perp);
  if (pl < 1e-9) { copy(dir, restDir); return; }
  copy(dir, restDir); dir[0] *= Math.cos(maxAngle); dir[1] *= Math.cos(maxAngle); dir[2] *= Math.cos(maxAngle);
  addScaled(dir, perp, Math.sin(maxAngle) / pl);
}

function toDirection(out, tail, head, fallback) {
  sub(out, tail, head);
  const l = len(out);
  if (l < 1e-9) copy(out, fallback); else { out[0] /= l; out[1] /= l; out[2] /= l; }
}

// One integration pass of length h for one joint. head and restDir come from the animated pose this frame;
// colliders are in world space; external is a per-length acceleration (wind). Returns the unit swing direction.
export function stepJoint(joint, head, restDir, p, colliders, h, external, out = vec()) {
  const keep = (1 - p.drag) ** (h / STEP_S), L = joint.length;
  const next = copy(tmp.next, joint.tail);
  addScaled(next, sub(tmp.d, joint.tail, joint.prev), keep);
  addScaled(next, restDir, p.stiffness * h * L);
  addScaled(next, p.gravityDir, p.gravity * h * L);
  if (external) addScaled(next, external, p.wind * h * L);
  toDirection(out, next, head, restDir);
  // Collide on the length-constrained tail, twice, so re-normalising cannot pull it back inside.
  for (let pass = 0; pass < COLLIDE_PASSES && colliders.length; pass += 1) {
    copy(next, head); addScaled(next, out, L);
    for (const c of colliders) collide(next, c, p.hitRadius * (p.scale ?? 1));
    toDirection(out, next, head, restDir);
  }
  clampAngle(out, restDir, (p.maxAngleDeg * Math.PI) / 180);
  copy(joint.prev, joint.tail);
  copy(joint.tail, head); addScaled(joint.tail, out, L);
  return out;
}
