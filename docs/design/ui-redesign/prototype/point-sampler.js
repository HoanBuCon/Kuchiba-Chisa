// Samples the particle stage's points straight from the solid GLB (spec 10.8, round 9): area-weighted over every mesh,
// with each point's surface normal and material colour, in the same frame as the baked points/*.bin (bbox centred, the
// longest half-extent = 1). Denser than the 16k bake and carries what the shader needs for silhouette and tint.
import * as THREE from 'three';
import { gltfLoader } from './three-loaders.js';
import { partFor, displayColour } from './point-colour.js';

const ASSETS = '/frontend/public/game-assets/';
const SOURCES = { kumokiri: 'models/kumokiri/kumokiri.glb', tacet_mark: 'models/tacet_mark/tacet_mark.glb' };

// World-space triangles of one mesh with a cumulative-area table, so a uniform draw lands uniformly on the surface.
// (The vendored three.js ships only loaders and utils, so this replaces the MeshSurfaceSampler addon.)
function surfaceOf(mesh) {
  const pos = mesh.geometry.attributes.position, nor = mesh.geometry.attributes.normal, idx = mesh.geometry.index;
  const count = (idx ? idx.count : pos.count) / 3, normalMatrix = new THREE.Matrix3().getNormalMatrix(mesh.matrixWorld);
  const v = new Float32Array(count * 9), n = new Float32Array(count * 9), cum = new Float64Array(count);
  const a = new THREE.Vector3(), b = new THREE.Vector3(), c = new THREE.Vector3(), t = new THREE.Vector3();
  let total = 0;
  for (let f = 0; f < count; f += 1) {
    const ids = [0, 1, 2].map((k) => (idx ? idx.getX(f * 3 + k) : f * 3 + k));
    [a, b, c].forEach((p, k) => { p.fromBufferAttribute(pos, ids[k]).applyMatrix4(mesh.matrixWorld); v.set([p.x, p.y, p.z], f * 9 + k * 3); });
    ids.forEach((id, k) => { (nor ? t.fromBufferAttribute(nor, id) : t.set(0, 0, 1)).applyMatrix3(normalMatrix).normalize(); n.set([t.x, t.y, t.z], f * 9 + k * 3); });
    total += new THREE.Triangle(a, b, c).getArea(); cum[f] = total;
  }
  return { v, n, cum, total };
}

// One uniform point on the surface: pick a triangle by area (binary search), then uniform barycentric coordinates.
function drawPoint(surface, rng, outP, outN) {
  const { v, n, cum, total } = surface, x = rng() * total;
  let lo = 0, hi = cum.length - 1;
  while (lo < hi) { const mid = (lo + hi) >> 1; if (cum[mid] < x) lo = mid + 1; else hi = mid; }
  let r1 = rng(), r2 = rng();
  if (r1 + r2 > 1) { r1 = 1 - r1; r2 = 1 - r2; }
  const w = [1 - r1 - r2, r1, r2], o = lo * 9;
  for (let k = 0; k < 3; k += 1) {
    outP[k] = w[0] * v[o + k] + w[1] * v[o + 3 + k] + w[2] * v[o + 6 + k];
    outN[k] = w[0] * n[o + k] + w[1] * n[o + 3 + k] + w[2] * n[o + 6 + k];
  }
  const len = Math.hypot(outN[0], outN[1], outN[2]) || 1;
  outN[0] /= len; outN[1] /= len; outN[2] /= len;
}

// Deterministic, so every visit samples the same cloud.
function seeded(seed) { let x = seed; return () => (x = (x * 16807) % 2147483647) / 2147483647; }

// Splits n points over the meshes by world-space area, so a large blade is not starved by a dense small charm.
function allocate(areas, n) {
  const total = areas.reduce((s, a) => s + a, 0), counts = areas.map((a) => Math.floor((a / total) * n));
  for (let i = 0, left = n - counts.reduce((s, c) => s + c, 0); left > 0; i = (i + 1) % counts.length, left -= 1) counts[i] += 1;
  return counts;
}

export async function samplePoints(name, n) {
  const src = SOURCES[name];
  if (!src) return null;
  const gltf = await gltfLoader().loadAsync(ASSETS + src);
  const root = gltf.scene; root.updateMatrixWorld(true);
  const box = new THREE.Box3().setFromObject(root), centre = box.getCenter(new THREE.Vector3()), size = box.getSize(new THREE.Vector3());
  const scale = 2 / Math.max(size.x, size.y, size.z);
  const meshes = []; root.traverse((o) => { if (o.isMesh) meshes.push(o); });
  const surfaces = meshes.map(surfaceOf), counts = allocate(surfaces.map((x) => x.total), n);
  const pos = new Float32Array(n * 3), nrm = new Float32Array(n * 3), col = new Float32Array(n * 3), part = new Float32Array(n);
  const p = [0, 0, 0], q = [0, 0, 0], piv = [0, 0, 0], rng = seeded(7);
  let pivots = 0, k = 0;
  meshes.forEach((mesh, m) => {
    const id = partFor(mesh), rgb = displayColour(mesh.material.color.toArray());
    for (let i = 0; i < counts[m]; i += 1, k += 1) {
      drawPoint(surfaces[m], rng, p, q);
      const x = (p[0] - centre.x) * scale, y = (p[1] - centre.y) * scale, z = (p[2] - centre.z) * scale;
      pos.set([x, y, z], k * 3); nrm.set(q, k * 3); col.set(rgb, k * 3); part[k] = id;
      if (id === 2) { piv[0] += x; piv[1] += y; piv[2] += z; pivots += 1; }
    }
  });
  return { pos, nrm, col, part, pivot: pivots ? piv.map((v) => v / pivots) : [0, 0, 0], baked: true, sampled: true };
}
