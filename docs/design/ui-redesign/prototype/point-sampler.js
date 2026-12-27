// Samples the particle stage's points straight from the solid GLB (spec 10.8, round 9): area-weighted over every mesh,
// with each point's surface normal and colour (base-colour texture at its UV when the material has one, else the flat
// material colour), in the same frame as the baked points/*.bin (bbox centred, the
// longest half-extent = 1). Denser than the 16k bake and carries what the shader needs for silhouette and tint.
import * as THREE from 'three';
import { gltfLoader } from './three-loaders.js';
import { partFor, displayColour, texelAt, sampleWeight } from './point-colour.js';
import { kumokiriSrc } from './kumokiri-source.js';

const ASSETS = '/frontend/public/game-assets/';
const SOURCES = { kumokiri: kumokiriSrc(location.search), tacet_mark: 'models/tacet_mark/tacet_mark.glb' };
// Thinnest strip, as a share of the model's length, that still gets points: the Norinde charm cord and dial lever are
// about 0.1% wide, so pure area weighting left gaps that read as the charm floating off the ring (review 27/12).
const MIN_STRIP = 0.003;

// World-space triangles of one mesh with a cumulative weight table (area, floored for thin strips), so a draw lands
// uniformly on broad surfaces and still reaches thin connectors.
// (The vendored three.js ships only loaders and utils, so this replaces the MeshSurfaceSampler addon.)
function surfaceOf(mesh, minWidth) {
  const { position: pos, normal: nor, uv: tex } = mesh.geometry.attributes, idx = mesh.geometry.index;
  const count = (idx ? idx.count : pos.count) / 3, normalMatrix = new THREE.Matrix3().getNormalMatrix(mesh.matrixWorld);
  const v = new Float32Array(count * 9), n = new Float32Array(count * 9), cum = new Float64Array(count);
  const uv = tex ? new Float32Array(count * 6) : null;
  const a = new THREE.Vector3(), b = new THREE.Vector3(), c = new THREE.Vector3(), t = new THREE.Vector3();
  let total = 0;
  for (let f = 0; f < count; f += 1) {
    const ids = [0, 1, 2].map((k) => (idx ? idx.getX(f * 3 + k) : f * 3 + k));
    [a, b, c].forEach((p, k) => { p.fromBufferAttribute(pos, ids[k]).applyMatrix4(mesh.matrixWorld); v.set([p.x, p.y, p.z], f * 9 + k * 3); });
    ids.forEach((id, k) => { (nor ? t.fromBufferAttribute(nor, id) : t.set(0, 0, 1)).applyMatrix3(normalMatrix).normalize(); n.set([t.x, t.y, t.z], f * 9 + k * 3); });
    if (uv) ids.forEach((id, k) => uv.set([tex.getX(id), tex.getY(id)], f * 6 + k * 2));
    const longest = Math.sqrt(Math.max(a.distanceToSquared(b), b.distanceToSquared(c), c.distanceToSquared(a)));
    total += sampleWeight(new THREE.Triangle(a, b, c).getArea(), longest, minWidth); cum[f] = total;
  }
  return { v, n, uv, cum, total };
}

// One uniform point on the surface: pick a triangle by area (binary search), then uniform barycentric coordinates.
// Writes position, normal and (when the mesh has UVs) texture coordinate.
function drawPoint(surface, rng, outP, outN, outUV) {
  const { v, n, uv, cum, total } = surface, x = rng() * total;
  let lo = 0, hi = cum.length - 1;
  while (lo < hi) { const mid = (lo + hi) >> 1; if (cum[mid] < x) lo = mid + 1; else hi = mid; }
  let r1 = rng(), r2 = rng();
  if (r1 + r2 > 1) { r1 = 1 - r1; r2 = 1 - r2; }
  const w = [1 - r1 - r2, r1, r2], o = lo * 9;
  for (let k = 0; k < 3; k += 1) {
    outP[k] = w[0] * v[o + k] + w[1] * v[o + 3 + k] + w[2] * v[o + 6 + k];
    outN[k] = w[0] * n[o + k] + w[1] * n[o + 3 + k] + w[2] * n[o + 6 + k];
  }
  if (uv) for (let k = 0; k < 2; k += 1) outUV[k] = w[0] * uv[lo * 6 + k] + w[1] * uv[lo * 6 + 2 + k] + w[2] * uv[lo * 6 + 4 + k];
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

// RGBA pixels of a loaded texture, read once through a 2D canvas (the GLTF loader keeps glTF's top-left UV origin).
function pixelsOf(texture) {
  const img = texture?.image;
  if (!img?.width) return null;
  const canvas = new OffscreenCanvas(img.width, img.height), ctx = canvas.getContext('2d', { willReadFrequently: true });
  ctx.drawImage(img, 0, 0);
  return ctx.getImageData(0, 0, img.width, img.height);
}

export async function samplePoints(name, n) {
  const src = SOURCES[name];
  if (!src) return null;
  const gltf = await gltfLoader().loadAsync(ASSETS + src);
  const root = gltf.scene; root.updateMatrixWorld(true);
  const box = new THREE.Box3().setFromObject(root), centre = box.getCenter(new THREE.Vector3()), size = box.getSize(new THREE.Vector3());
  const scale = 2 / Math.max(size.x, size.y, size.z);
  const meshes = []; root.traverse((o) => { if (o.isMesh) meshes.push(o); });
  const minWidth = MIN_STRIP * Math.max(size.x, size.y, size.z);
  const surfaces = meshes.map((mesh) => surfaceOf(mesh, minWidth)), counts = allocate(surfaces.map((x) => x.total), n);
  const pos = new Float32Array(n * 3), nrm = new Float32Array(n * 3), col = new Float32Array(n * 3), part = new Float32Array(n);
  const p = [0, 0, 0], q = [0, 0, 0], st = [0, 0], piv = [0, 0, 0], rng = seeded(7), images = new Map();
  let pivots = 0, k = 0;
  meshes.forEach((mesh, m) => {
    const id = partFor(mesh), tint = mesh.material.color.toArray(), metal = mesh.material.metalness ?? 0, map = mesh.material.map;
    const flat = displayColour(tint, metal);
    if (map && !images.has(map)) images.set(map, pixelsOf(map));
    const pixels = map && surfaces[m].uv ? images.get(map) : null;
    for (let i = 0; i < counts[m]; i += 1, k += 1) {
      drawPoint(surfaces[m], rng, p, q, st);
      const rgb = pixels ? displayColour(texelAt(pixels, st[0], st[1]).map((c, j) => c * tint[j]), metal) : flat;
      const x = (p[0] - centre.x) * scale, y = (p[1] - centre.y) * scale, z = (p[2] - centre.z) * scale;
      pos.set([x, y, z], k * 3); nrm.set(q, k * 3); col.set(rgb, k * 3); part[k] = id;
      if (id === 2) { piv[0] += x; piv[1] += y; piv[2] += z; pivots += 1; }
    }
  });
  // The hinge is the pivot node's origin (the rig's Bone_Prop002 head), the same point the metal view turns about.
  const hinge = root.getObjectByName('pivot')?.getWorldPosition(new THREE.Vector3());
  const pivot = hinge ? [(hinge.x - centre.x) * scale, (hinge.y - centre.y) * scale, (hinge.z - centre.z) * scale]
    : pivots ? piv.map((v) => v / pivots) : [0, 0, 0];
  return { pos, nrm, col, part, pivot, baked: true, sampled: true };
}
