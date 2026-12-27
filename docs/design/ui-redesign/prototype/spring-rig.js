// Maps spring-bones.js onto a three.js skeleton (spec 10.10c, tech 2.17). Chains come from glTF extras
// (`chisa_springs`) or the `chisa_<outfit>_springs.json` sidecar; with neither, the rig is inactive and costs nothing.
import * as THREE from 'three';
import {
  STEP_S, SUBSTEPS, endOffset, parseSpringSpec, chainsForTier, createClock, createJoint, resetJoint, stepJoint, idleWind, vec,
} from './spring-bones.js';

const COST_EASE = 0.05;   // EMA weight of the per-frame cost readout
const _q = new THREE.Quaternion(), _qw = new THREE.Quaternion(), _qd = new THREE.Quaternion();
const _v = new THREE.Vector3(), _t = new THREE.Vector3(), _s = new THREE.Vector3(), _p = new THREE.Vector3();
const toArr = (o, v) => { o[0] = v.x; o[1] = v.y; o[2] = v.z; return o; };

// Embedded extras win; otherwise the sidecar next to the GLB. A missing sidecar is normal: no physics.
export async function loadSpringSpec(gltf, sidecarUrl) {
  const embedded = parseSpringSpec(gltf.parser?.json?.extras?.chisa_springs ?? gltf.scene.userData?.chisa_springs);
  if (embedded) return embedded;
  try {
    const res = await fetch(sidecarUrl);
    return res.ok ? parseSpringSpec(await res.json()) : null;
  } catch { return null; }
}

function chainBones(root, chain) {
  if (chain.bones) return chain.bones.map((n) => root.getObjectByName(n)).filter(Boolean);
  const out = [];
  for (let b = root.getObjectByName(chain.root); b?.isBone; b = b.children.filter((c) => c.isBone).length === 1 ? b.children.find((c) => c.isBone) : null) out.push(b);
  return out;
}

// The tail is the next bone, else the first child bone, else the sidecar rest axis, else the last segment extended.
function tailOffset(bone, next, prevOffset, restAxis) {
  const child = next ?? bone.children.find((c) => c.isBone);
  if (child) return child.position.clone();
  const end = endOffset(restAxis?.[bone.name], bone.position.length());
  if (end) return new THREE.Vector3().fromArray(end);
  return prevOffset ? prevOffset.clone() : null;
}

function buildJoints(root, chain) {
  const bones = chainBones(root, chain), joints = [];
  let prevOffset = null;
  bones.forEach((bone, i) => {
    if (i < chain.fixedRoots) return;
    const offset = tailOffset(bone, bones[i + 1], prevOffset, chain.restAxis);
    if (!offset || offset.lengthSq() < 1e-12) return;
    prevOffset = offset;
    const head = bone.getWorldPosition(new THREE.Vector3()), tail = offset.clone().applyMatrix4(bone.matrixWorld);
    const L = head.distanceTo(tail);
    joints.push({ bone, offset, axis: offset.clone().normalize(), bind: bone.quaternion.clone(), anim: new THREE.Quaternion(),
      state: createJoint(toArr(vec(), head), toArr(vec(), tail.sub(head).normalize()), L), fresh: true, rest: vec(), head: vec() });
  });
  return joints;
}

function buildColliders(root, spec) {
  return spec.colliders.map((c) => ({ ...c, node: root.getObjectByName(c.bone), world: { shape: c.shape, center: vec(), a: vec(), b: vec(), radius: c.radius } }))
    .filter((c) => c.node);
}

function debugMarkers(colliders) {
  const mat = new THREE.MeshBasicMaterial({ color: 0x31d0ff, wireframe: true, depthTest: false, transparent: true, opacity: 0.6 });
  const group = [];
  for (const c of colliders) {
    for (const p of c.shape === 'capsule' ? [c.offset, c.tail] : [c.offset]) {
      const m = new THREE.Mesh(new THREE.SphereGeometry(c.radius, 12, 8), mat);
      m.position.fromArray(p); m.renderOrder = 999; c.node.add(m); group.push(m);
    }
  }
  return group;
}

export function createSpringRig(root, spec, { tier = 'high' } = {}) {
  const chains = chainsForTier(spec, tier);
  if (!root || !chains.length) return { active: false, joints: 0, restore() {}, update() {}, adopt() {}, list: () => [], colliders: () => [], setDebug() {}, cost: () => 0, stepCost: () => 0 };
  root.updateMatrixWorld(true);
  const colliders = buildColliders(root, spec), byName = new Map(colliders.map((c) => [c.name, c]));
  const built = chains.map((c) => ({ p: c, joints: buildJoints(root, c), colliders: c.colliders.map((n) => byName.get(n)).filter(Boolean).map((k) => k.world) }))
    .filter((c) => c.joints.length);
  const all = built.flatMap((c) => c.joints), clock = createClock(), wind = vec(), head = vec(), rest = vec(), dir = vec();
  let markers = null, cost = 0, stepCost = 0, time = 0;

  const updateColliders = () => {
    for (const c of colliders) {
      c.node.matrixWorld.decompose(_t, _q, _s);
      c.world.radius = c.radius * _s.x;
      toArr(c.world.center, _p.fromArray(c.offset).applyMatrix4(c.node.matrixWorld));
      toArr(c.world.a, _p); if (c.tail) toArr(c.world.b, _p.fromArray(c.tail).applyMatrix4(c.node.matrixWorld));
    }
  };
  const setLocal = (j, q) => {
    j.bone.quaternion.copy(q); j.bone.updateMatrix();
    j.bone.matrixWorld.multiplyMatrices(j.bone.parent.matrixWorld, j.bone.matrix);
  };
  // One pass along every chain: mode 'step' integrates for h seconds, 'reset' snaps to rest, 'pose' re-applies the tails.
  const pass = (mode, h) => {
    for (const c of built) {
      for (const j of c.joints) {
        setLocal(j, j.anim);
        j.bone.matrixWorld.decompose(_t, _qw, _s);
        toArr(head, _t); toArr(rest, _v.copy(j.offset).applyMatrix4(j.bone.matrixWorld).sub(_t).normalize());
        c.p.scale = _s.x; j.rest.set(rest); j.head.set(head); // kept for inspection in the page
        // First frame (load or swap without a matching bone): tails start on the animated rest pose, never at bind.
        if (mode === 'reset' || j.fresh) { resetJoint(j.state, head, rest); j.fresh = false; }
        else if (mode === 'step') stepJoint(j.state, head, rest, c.p, c.colliders, h, wind, dir);
        _v.set(j.state.tail[0] - head[0], j.state.tail[1] - head[1], j.state.tail[2] - head[2]).normalize();
        _v.applyQuaternion(_qw.invert());
        setLocal(j, _q.copy(j.anim).multiply(_qd.setFromUnitVectors(j.axis, _v)));
      }
    }
  };

  return {
    active: true,
    joints: all.length,
    // Back to the bind pose before the mixer runs, so unkeyed spring bones do not read last frame's simulation as animation.
    restore() { for (const j of all) j.bone.quaternion.copy(j.bind); },
    // Call after mixer.update() and a world-matrix update of the model.
    update(dt) {
      const t0 = performance.now();
      for (const j of all) j.anim.copy(j.bone.quaternion);
      updateColliders();
      const { steps, reset } = clock.advance(dt);
      if (reset) pass('reset', 0);
      for (let s = 0; s < steps; s += 1) {
        time += STEP_S; idleWind(time, wind);
        for (let k = 0; k < SUBSTEPS; k += 1) pass('step', STEP_S / SUBSTEPS);
      }
      if (!steps && !reset) pass('pose', 0);
      const ms = performance.now() - t0;
      cost += (ms - cost) * COST_EASE;
      if (steps) stepCost += (ms / steps - stepCost) * COST_EASE; // one 60 Hz step, the figure the 1 ms budget is about
    },
    // Carries chain state over an outfit swap for every joint whose bone name matches.
    adopt(other) {
      const map = new Map(other.list().map((j) => [j.bone.name, j.state]));
      for (const j of all) { const s = map.get(j.bone.name); if (s) { j.state.tail.set(s.tail); j.state.prev.set(s.prev); j.fresh = false; } }
    },
    list: () => all,
    // World-space colliders as of the last update, for the penetration gate in the page.
    colliders: () => colliders.map((c) => ({ name: c.name, ...c.world })),
    setDebug(on) {
      if (on && !markers) markers = debugMarkers(colliders);
      markers?.forEach((m) => { m.visible = on; });
    },
    cost: () => cost,
    stepCost: () => stepCost,
  };
}
