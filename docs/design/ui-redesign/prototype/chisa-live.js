// Live Chisa (spec 10.10, 10.10b; tech 2.15, 2.17): three.js, toon shading, emotion crossfades, outfit dissolve, zoom and rotate.
// Lazy-loaded only when vendor/three exists and the stage nears the viewport; the stills module is the fallback.
import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { DRACOLoader } from 'three/addons/loaders/DRACOLoader.js';
import { selectOutfit, resolveTransition } from './outfit-policy.js';
import { targetWeights, createTween, BLEND_S, REDUCED_BLEND_S } from './emotion-blend.js';
import { bindView, clamp } from './view-controls.js';

const ASSETS = '/frontend/public/game-assets/';
const DRACO_PATH = new URL('./vendor/three/examples/jsm/libs/draco/gltf/', import.meta.url).href; // same-origin (Q25)
const QUERY = new URLSearchParams(location.search);
const REDUCED = matchMedia('(prefers-reduced-motion: reduce)').matches || QUERY.has('reduced');
const LOW_TIER = QUERY.get('tier') === 'low' || (navigator.hardwareConcurrency || 8) <= 4;
const MAX_DPR = LOW_TIER ? 1 : 2;
const DISSOLVE_S = REDUCED ? 0 : 0.8;
const OUTFIT_FADE_S = 0.15;              // reduced motion: a short opacity cut instead of the dissolve
const OUTLINE = 0.0022;                  // inverted-hull width as a fraction of model height
const RIM = 0.22;
const FACE_MATERIALS = /face|eye|facial|star/i;
const RED = new THREE.Color('#E8273E');
const INK = new THREE.Color('#1a0f14');
// Bust (zoom 1) to full body (zoom 0): visible height and look-at height, as fractions of model height.
const FRAMING = { bust: { view: 0.34, look: 0.86 }, body: { view: 1.12, look: 0.5 } };
// Expression morphs only the swimsuit GLB carries; driven on top of the shared clips (spec 10.10).
const OUTFIT_MORPHS = { swimsuit: { joy: 'swimsuit__star_eyes', attachment: 'swimsuit__heart_eyes', shyness: 'swimsuit__blush', sadness: 'swimsuit__tears', curiosity: 'swimsuit__question', irritation: 'swimsuit__sweat' } };

function gradient(steps) {
  const tex = new THREE.DataTexture(new Uint8Array(steps), steps.length, 1, THREE.RedFormat);
  tex.minFilter = tex.magFilter = THREE.NearestFilter; tex.needsUpdate = true;
  return tex;
}
const BODY_RAMP = gradient([150, 210, 255]);  // three bands; the darkest stays bright enough to keep anime colour
const FACE_RAMP = gradient([225, 255]);       // the face is almost always lit

// Shared per-model uniforms: one write moves the dissolve of every material in that outfit.
function dissolveUniforms() {
  return { uDissolveOn: { value: 0 }, uDissolve: { value: 0 }, uSide: { value: 1 }, uSeedMode: { value: 0 },
    uSeeds: { value: [new THREE.Vector3(), new THREE.Vector3(), new THREE.Vector3()] }, uScale: { value: 1 },
    uEdge: { value: RED }, uRim: { value: RIM } };
}

const NOISE = `
float dHash(vec3 p) { p = fract(p * 0.3183099 + 0.1); p *= 17.0; return fract(p.x * p.y * p.z * (p.x + p.y + p.z)); }
float dNoise(vec3 x) { vec3 i = floor(x), f = fract(x); f = f * f * (3.0 - 2.0 * f);
  return mix(mix(mix(dHash(i), dHash(i + vec3(1,0,0)), f.x), mix(dHash(i + vec3(0,1,0)), dHash(i + vec3(1,1,0)), f.x), f.y),
             mix(mix(dHash(i + vec3(0,0,1)), dHash(i + vec3(1,0,1)), f.x), mix(dHash(i + vec3(0,1,1)), dHash(i + vec3(1,1,1)), f.x), f.y), f.z); }
float dField(vec3 p) {
  float n = dNoise(p / uScale * 9.0);
  if (uSeedMode < 0.5) return n;
  float d = min(min(distance(p, uSeeds[0]), distance(p, uSeeds[1])), distance(p, uSeeds[2])) / uScale;
  return clamp(d * 1.6 + (n - 0.5) * 0.25, 0.0, 1.0); // damage spreads outward from the seeds with a ragged front
}`;

function toonize(src, uniforms) {
  const face = FACE_MATERIALS.test(src.name);
  const mat = new THREE.MeshToonMaterial({
    name: src.name, color: src.color, map: src.map, alphaMap: src.alphaMap, gradientMap: face ? FACE_RAMP : BODY_RAMP,
    transparent: src.transparent, alphaTest: src.alphaTest, opacity: src.opacity, side: THREE.DoubleSide,
    depthWrite: !src.transparent, normalMap: face ? null : src.normalMap,
  });
  mat.onBeforeCompile = (shader) => {
    Object.assign(shader.uniforms, uniforms);
    shader.vertexShader = 'varying vec3 vDissolvePos;\n' + shader.vertexShader
      .replace('#include <skinning_vertex>', '#include <skinning_vertex>\nvDissolvePos = transformed;');
    shader.fragmentShader = `varying vec3 vDissolvePos;
uniform float uDissolveOn, uDissolve, uSide, uSeedMode, uScale, uRim; uniform vec3 uSeeds[3]; uniform vec3 uEdge;
${NOISE}\n` + shader.fragmentShader
      .replace('#include <clipping_planes_fragment>', `#include <clipping_planes_fragment>
float dEdge = 0.0;
if (uDissolveOn > 0.5) { float n = dField(vDissolvePos); if (uSide * (n - uDissolve) < 0.0) discard; dEdge = 1.0 - smoothstep(0.0, 0.04, abs(n - uDissolve)); }`)
      .replace('#include <opaque_fragment>', `float rim = smoothstep(0.6, 0.95, 1.0 - abs(dot(normal, normalize(vViewPosition))));
outgoingLight += outgoingLight * rim * uRim;
outgoingLight = mix(outgoingLight, uEdge * 1.6, dEdge * uDissolveOn);
#include <opaque_fragment>`);
  };
  return mat;
}

// Back-face hull pushed along the normal before skinning, sharing skeleton and morph influences with its source.
function outlineFor(mesh, width) {
  const mat = new THREE.MeshBasicMaterial({ color: INK, side: THREE.BackSide });
  mat.onBeforeCompile = (shader) => {
    shader.uniforms.uOutline = { value: width };
    shader.vertexShader = 'uniform float uOutline;\n' + shader.vertexShader
      .replace('#include <begin_vertex>', '#include <begin_vertex>\ntransformed += normalize(normal) * uOutline;');
  };
  const hull = mesh.isSkinnedMesh ? new THREE.SkinnedMesh(mesh.geometry, mat) : new THREE.Mesh(mesh.geometry, mat);
  if (mesh.isSkinnedMesh) hull.bind(mesh.skeleton, mesh.bindMatrix);
  if (mesh.morphTargetInfluences) { hull.morphTargetInfluences = mesh.morphTargetInfluences; hull.morphTargetDictionary = mesh.morphTargetDictionary; }
  hull.frustumCulled = false; hull.userData.outline = true;
  return hull;
}

function prepareOutfit(gltf, name) {
  const root = gltf.scene, uniforms = dissolveUniforms(), hulls = [], morphMeshes = [];
  const box = new THREE.Box3().setFromObject(root), size = box.getSize(new THREE.Vector3());
  uniforms.uScale.value = size.y;
  // Seeds for default -> torn: chest, left sleeve, right hip, in the meshes' own (post-skin) space.
  const c = box.getCenter(new THREE.Vector3());
  uniforms.uSeeds.value[0].set(c.x, box.min.y + size.y * 0.72, c.z + size.z * 0.3);
  uniforms.uSeeds.value[1].set(c.x - size.x * 0.3, box.min.y + size.y * 0.62, c.z);
  uniforms.uSeeds.value[2].set(c.x + size.x * 0.15, box.min.y + size.y * 0.45, c.z);
  const meshes = [];
  root.traverse((o) => { if (o.isMesh) meshes.push(o); });
  meshes.forEach((o) => {
    o.frustumCulled = false;
    o.material = toonize(o.material, uniforms);
    if (o.morphTargetDictionary) morphMeshes.push(o);
    // The hull is a child of its mesh so it shares the world matrix the skeleton was bound with.
    if (!LOW_TIER && !o.material.transparent && !FACE_MATERIALS.test(o.material.name)) { const h = outlineFor(o, OUTLINE * size.y); o.add(h); hulls.push(h); }
  });
  const mixer = new THREE.AnimationMixer(root), actions = new Map();
  for (const clip of gltf.animations) {
    const a = mixer.clipAction(clip);
    if (clip.name.startsWith('trans__') || clip.name.includes('__trans__')) { a.setLoop(THREE.LoopOnce, 1); a.clampWhenFinished = true; }
    a.setEffectiveWeight(0); a.play(); actions.set(clip.name, a);
  }
  return { name, root, uniforms, hulls, morphMeshes, mixer, actions, clips: new Set(actions.keys()), box, size };
}

function applyWeights(outfit, weights) {
  for (const [name, a] of outfit.actions) {
    const w = weights[name] ?? 0;
    a.enabled = w > 0; a.setEffectiveWeight(w);
  }
}

// Clip time carries over so the pose does not jump when the mesh changes.
function copyClipTimes(from, to) {
  for (const [name, a] of from.actions) { const b = to.actions.get(name); if (b) b.time = a.time; }
}

export async function mountChisaLive(root, { onChange, followEmotion = () => true } = {}) {
  const manifest = await fetch(ASSETS + 'manifest.json').then((r) => r.json());
  const spec = manifest.models.chisa;
  const canvas = document.createElement('canvas');
  canvas.className = 'live-canvas'; canvas.tabIndex = 0;
  canvas.setAttribute('aria-label', 'Chisa: kéo để xoay, cuộn hoặc + - để phóng to');
  root.prepend(canvas);
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: !LOW_TIER, alpha: true, powerPreference: 'high-performance' });
  renderer.setPixelRatio(Math.min(devicePixelRatio || 1, MAX_DPR));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.NeutralToneMapping; renderer.toneMappingExposure = 1;
  const scene = new THREE.Scene(), pivot = new THREE.Group(); scene.add(pivot);
  const camera = new THREE.PerspectiveCamera(22, 1, 0.05, 50);
  const key = new THREE.DirectionalLight(0xffffff, 2.4); key.position.set(-1.2, 2.2, 2.4); scene.add(key);
  scene.add(new THREE.HemisphereLight(0xfff4f6, 0x3a2a40, 1.1));

  const draco = new DRACOLoader().setDecoderPath(DRACO_PATH);
  const loader = new GLTFLoader().setDRACOLoader(draco);
  const cache = new Map();
  const load = (name) => {
    if (!cache.has(name)) {
      const entry = spec.outfits[name], src = (!LOW_TIER && entry.hq) || entry.src;
      cache.set(name, loader.loadAsync(ASSETS + src).then((g) => prepareOutfit(g, name)));
    }
    return cache.get(name);
  };

  let current = await load(spec.default), incoming = null, dissolveT = 0;
  pivot.add(current.root);
  const view = { yaw: 0, omega: 0, zoom: 1 };
  // Chisa has no idle turn: she faces the person talking to her, and a turning face hides the expression being shown.
  const controls = bindView(canvas, view, { idleSpeed: 0, reduced: REDUCED, home: { yaw: 0, zoom: 1 } });

  let emotions = null, memo = { shown: spec.default, pending: null, held: 0 }, label = null, pendingFinal = null;
  const tween = createTween(), blendS = REDUCED ? REDUCED_BLEND_S : BLEND_S;
  const neutral = () => ({ weights: { idle: 1 }, label: null });
  const target = () => (emotions ? targetWeights(emotions, memo.shown, current.clips) : neutral());

  const retargetEmotion = () => {
    const next = target();
    const trans = !REDUCED && label !== next.label ? resolveTransition(memo.shown, label, next.label, current.clips) : null;
    label = next.label;
    if (trans) {
      const a = current.actions.get(trans); a.reset(); a.play();
      tween.retarget({ [trans]: 1 }, blendS);
      pendingFinal = { at: Math.max(blendS, a.getClip().duration - blendS), weights: next.weights, t: 0 };
    } else { pendingFinal = null; tween.retarget(next.weights, blendS); }
    onChange?.({ outfit: memo.shown, clip: Object.keys(next.weights).sort((x, y) => next.weights[y] - next.weights[x])[0], label, pending: memo.pending, transition: trans });
  };

  const startOutfitSwap = async (name) => {
    const next = await load(name);
    if (incoming || next === current) return;
    copyClipTimes(current, next); applyWeights(next, tween.value()); next.mixer.update(0);
    incoming = next; dissolveT = 0; pivot.add(next.root);
    const seeded = current.name === 'default' && name === 'torn';
    for (const [o, side] of [[current, 1], [next, -1]]) {
      Object.assign(o.uniforms.uDissolveOn, { value: DISSOLVE_S ? 1 : 0 });
      o.uniforms.uSide.value = side; o.uniforms.uSeedMode.value = seeded ? 1 : 0; o.uniforms.uDissolve.value = -0.05;
      o.hulls.forEach((h) => { h.visible = false; });
    }
    if (!DISSOLVE_S) next.root.visible = false;
  };
  const finishOutfitSwap = () => {
    pivot.remove(current.root);
    current.uniforms.uDissolveOn.value = 0; incoming.uniforms.uDissolveOn.value = 0;
    incoming.root.visible = true; incoming.hulls.forEach((h) => { h.visible = true; });
    current = incoming; incoming = null;
  };

  const resize = () => {
    const w = canvas.clientWidth, h = canvas.clientHeight;
    if (!w || !h) return;
    renderer.setSize(w, h, false); camera.aspect = w / h; camera.updateProjectionMatrix();
  };
  new ResizeObserver(resize).observe(canvas); resize();

  const frame = () => {
    const z = clamp(view.zoom, 0, 1), H = current.size.y, k = z * z * (3 - 2 * z);
    const viewH = H * (FRAMING.body.view + (FRAMING.bust.view - FRAMING.body.view) * k);
    const lookY = current.box.min.y + H * (FRAMING.body.look + (FRAMING.bust.look - FRAMING.body.look) * k);
    const dist = viewH / 2 / Math.tan(THREE.MathUtils.degToRad(camera.fov / 2));
    camera.position.set(0, lookY, dist); camera.lookAt(0, lookY, 0);
  };

  const applyOutfitMorphs = (o) => {
    const table = OUTFIT_MORPHS[o.name];
    if (!table || !emotions) return;
    const show = targetWeights(emotions, o.name, o.clips);
    for (const m of o.morphMeshes) for (const [dim, morph] of Object.entries(table)) {
      const i = m.morphTargetDictionary[morph];
      if (i !== undefined) m.morphTargetInfluences[i] = dim === show.label ? clamp((emotions[dim] - 0.5) / 0.4, 0, 1) : 0;
    }
  };

  let last = 0, visible = true;
  new IntersectionObserver(([e]) => { visible = e.isIntersecting; }).observe(canvas);
  const tick = (t) => {
    requestAnimationFrame(tick);
    const dt = Math.min(0.05, last ? (t - last) / 1000 : 0); last = t;
    if (!visible || document.hidden) return;
    controls.tick(dt); pivot.rotation.y = view.yaw;
    if (pendingFinal && (pendingFinal.t += dt) >= pendingFinal.at) { tween.retarget(pendingFinal.weights, blendS); pendingFinal = null; }
    const weights = tween.step(dt);
    for (const o of incoming ? [current, incoming] : [current]) { applyWeights(o, weights); o.mixer.update(dt); applyOutfitMorphs(o); }
    if (incoming) {
      dissolveT += dt;
      const p = DISSOLVE_S ? dissolveT / DISSOLVE_S : dissolveT / OUTFIT_FADE_S;
      current.uniforms.uDissolve.value = incoming.uniforms.uDissolve.value = -0.05 + 1.15 * clamp(p, 0, 1);
      if (!DISSOLVE_S && p >= 0.5) { current.root.visible = false; incoming.root.visible = true; }
      if (p >= 1) finishOutfitSwap();
    }
    frame(); renderer.render(scene, camera);
  };
  requestAnimationFrame(tick);

  const api = {
    // Emotion updates arrive once per completed turn (tech 2.17); sliders call this too, but only turn() moves the outfit.
    setEmotions(next) { emotions = next ? { ...(emotions || {}), ...next } : null; retargetEmotion(); },
    turn() {
      const prev = memo.shown;
      memo = emotions ? selectOutfit(emotions, memo, undefined, { followEmotion: followEmotion() }) : { shown: spec.default, pending: null, held: 0 };
      if (memo.shown !== prev) startOutfitSwap(memo.shown);
      retargetEmotion();
    },
    resetView: () => controls.reset(),
    preload: (name) => load(name),
    state: () => ({ ...memo, label, view: { ...view }, swapping: !!incoming, weights: tween.value() }),
  };
  retargetEmotion();
  return api;
}
