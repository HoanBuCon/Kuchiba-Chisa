// Live Chisa (spec 10.10, 10.10b; tech 2.15, 2.17): three.js, toon shading, emotion crossfades, outfit dissolve, zoom and rotate.
// Lazy-loaded only when vendor/three exists and the stage nears the viewport; the stills module is the fallback.
import * as THREE from 'three';
import { gltfLoader } from './three-loaders.js';
import { selectOutfit, resolveTransition } from './outfit-policy.js';
import { targetWeights, createTween, BLEND_S, REDUCED_BLEND_S } from './emotion-blend.js';
import { bindView, clamp } from './view-controls.js';
import { readPose, writePose, shapeFace, shapeMouth, applyJoyRelax, splitMorphValues, band, applyOutfitMorphs } from './morph-pose.js';
import { createBlinker, composeBlink, BLINK_ENABLED } from './blink.js';
import { loadSpringSpec, createSpringRig } from './spring-rig.js';

const ASSETS = '/frontend/public/game-assets/';
const QUERY = new URLSearchParams(location.search);
const REDUCED = matchMedia('(prefers-reduced-motion: reduce)').matches || QUERY.has('reduced');
const LOW_TIER = QUERY.get('tier') === 'low' || (navigator.hardwareConcurrency || 8) <= 4;
const TIER = LOW_TIER ? 'low' : (QUERY.get('tier') || 'high');
const SHOW_COLLIDERS = QUERY.has('colliders');   // debug: wireframe spring colliders
// Spring physics stays off until the owner approves it (rollback switch): 'on' via ?physics=on or the debug toggle.
const PHYSICS_KEY = 'chisa.physics';
const physicsWanted = () => !REDUCED && (QUERY.get('physics') ?? localStorage.getItem(PHYSICS_KEY)) === 'on';
const NO_SPRINGS = createSpringRig(null, null);
const MAX_DPR = LOW_TIER ? 1 : 2;
const DISSOLVE_S = REDUCED ? 0 : 0.8;
const OUTFIT_FADE_S = 0.15;              // reduced motion: a short opacity cut instead of the dissolve
const OUTLINE_PX = 1.25;                 // screen-space hull width at the default (bust) framing, CSS px, every outfit
const OUTLINE_FADE = [1.05, 1.4];        // zoom band over which the line thins to nothing in close-up
const OUTLINE_MIN_PX = 0.1;              // below this the hulls are not drawn at all
// Hair strands, face parts and decals: a hull on thin or layered geometry reads as black spikes.
const OUTLINE_SKIP = /hair|bang|face|eye|facial|star|nevus|lash|brow|teeth|tooth|tongue|mouth|tacet|decal/i;
const OUTLINE_SHADE = 0.32;              // hull colour = base colour x this, instead of pure black
const RIM = 0.22;
const FACE_MATERIALS = /face|eye|facial|star|nevus|lash|brow|teeth|tooth|tongue|mouth/i;
// Eye and lash cards cut out, never blend: a sorted blend layer would pop over the lid as it closes (3D agent, v6 blink).
const EYE_CARD_MATERIALS = /eye|lash/i;
const EYE_CARD_ALPHA_TEST = 0.333;
const DECAL_MATERIALS = /tacet|decal/i;  // the Tacet Mark if it ships as a skinned decal mesh instead of baked skin
// Toon convention: the lit side shows the texture colour (key/pi + ambient/pi = 1), and no tone curve, so bright
// albedo such as the swimsuit's skin is not compressed and desaturated the way Neutral mapping did.
const KEY_LIGHT = 2.2, FILL_LIGHT = 0.95;
const RED = new THREE.Color('#E8273E');
// Bust (zoom 1) to full body (zoom 0): visible height and look-at height, as fractions of model height.
const FRAMING = { body: { view: 1.12, look: 0.5 }, bust: { view: 0.34, look: 0.86 }, face: { view: 0.17, look: 0.915 } };
const ZOOM_LIMITS = { min: 0, max: 1.5 }; // 0 full body, 1 bust (home), 1.5 face

function gradient(steps) {
  const tex = new THREE.DataTexture(new Uint8Array(steps), steps.length, 1, THREE.RedFormat);
  tex.minFilter = tex.magFilter = THREE.NearestFilter; tex.needsUpdate = true;
  return tex;
}
const BODY_RAMP = gradient([150, 210, 255]);  // three bands; the darkest stays bright enough to keep anime colour
const FACE_RAMP = gradient([225, 255]);       // the face is almost always lit
const DECAL_RAMP = gradient([235, 255]);      // ink stays crisp: no band pulls it into the shadow tone

// Shared per-model uniforms: one write moves the dissolve of every material in that outfit.
function dissolveUniforms() {
  return { uDissolveOn: { value: 0 }, uDissolve: { value: 0 }, uSide: { value: 1 }, uSeedMode: { value: 0 },
    uSeeds: { value: [new THREE.Vector3(), new THREE.Vector3(), new THREE.Vector3()] }, uScale: { value: 1 },
    uEdge: { value: RED }, uRim: { value: RIM }, uRootInv: { value: new THREE.Matrix4() } };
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
  const face = FACE_MATERIALS.test(src.name), decal = DECAL_MATERIALS.test(src.name), card = EYE_CARD_MATERIALS.test(src.name);
  const mat = new THREE.MeshToonMaterial({
    name: src.name, color: src.color, map: src.map, alphaMap: src.alphaMap,
    gradientMap: decal ? DECAL_RAMP : face ? FACE_RAMP : BODY_RAMP,
    transparent: (src.transparent && !card) || decal, alphaTest: card ? Math.max(src.alphaTest, EYE_CARD_ALPHA_TEST) : src.alphaTest,
    opacity: src.opacity, side: THREE.DoubleSide, depthWrite: (!src.transparent || card) && !decal, normalMap: face || decal ? null : src.normalMap,
  });
  // A decal sits on the skin under the sleeve window: pulled towards the camera in depth so it never z-fights.
  if (decal) Object.assign(mat, { polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -4 });
  const rim = face || decal ? 0 : 1; // no rim on eyes and highlights: it brightens their edges into a smear
  mat.onBeforeCompile = (shader) => {
    Object.assign(shader.uniforms, uniforms);
    // Root space, not mesh space: the glTF meshes carry their own scale, and the seeds and uScale are measured on the root.
    shader.vertexShader = 'varying vec3 vDissolvePos;\nuniform mat4 uRootInv;\n' + shader.vertexShader
      .replace('#include <skinning_vertex>', '#include <skinning_vertex>\nvDissolvePos = (uRootInv * modelMatrix * vec4(transformed, 1.0)).xyz;');
    shader.fragmentShader = `varying vec3 vDissolvePos;
uniform float uDissolveOn, uDissolve, uSide, uSeedMode, uScale, uRim; uniform vec3 uSeeds[3]; uniform vec3 uEdge;
${NOISE}\n` + shader.fragmentShader
      .replace('#include <clipping_planes_fragment>', `#include <clipping_planes_fragment>
float dEdge = 0.0;
if (uDissolveOn > 0.5) { float n = dField(vDissolvePos); if (uSide * (n - uDissolve) < 0.0) discard; dEdge = 1.0 - smoothstep(0.0, 0.018, abs(n - uDissolve)); }`)
      .replace('#include <opaque_fragment>', `float rim = smoothstep(0.6, 0.95, 1.0 - abs(dot(normal, normalize(vViewPosition))));
outgoingLight += outgoingLight * rim * uRim * ${rim}.0;
outgoingLight = mix(outgoingLight, uEdge * 1.2, dEdge * 0.85 * uDissolveOn);
#include <opaque_fragment>`);
  };
  return mat;
}

// Averaged normals per position so split normals at UV seams do not tear the extruded hull.
function smoothNormals(geometry) {
  if (geometry.getAttribute('smoothNormal')) return;
  const pos = geometry.getAttribute('position'), nor = geometry.getAttribute('normal'), sums = new Map(), keys = [];
  const q = (v) => Math.round(v * 1e4);
  for (let i = 0; i < pos.count; i += 1) {
    const k = `${q(pos.getX(i))},${q(pos.getY(i))},${q(pos.getZ(i))}`; keys.push(k);
    const acc = sums.get(k) || [0, 0, 0];
    acc[0] += nor.getX(i); acc[1] += nor.getY(i); acc[2] += nor.getZ(i); sums.set(k, acc);
  }
  const out = new Float32Array(pos.count * 3);
  keys.forEach((k, i) => { const [x, y, z] = sums.get(k), l = Math.hypot(x, y, z) || 1; out.set([x / l, y / l, z / l], i * 3); });
  geometry.setAttribute('smoothNormal', new THREE.BufferAttribute(out, 3));
}

const OUTLINE_VS = `
#include <common>
#include <morphtarget_pars_vertex>
#include <skinning_pars_vertex>
attribute vec3 smoothNormal;
uniform float uWidth; uniform vec2 uViewport;
varying vec2 vUv;
void main() {
  vUv = uv;
  vec3 objectNormal = smoothNormal;
  #include <morphnormal_vertex>
  #include <skinbase_vertex>
  #include <skinnormal_vertex>
  #include <begin_vertex>
  #include <morphtarget_vertex>
  #include <skinning_vertex>
  #include <project_vertex>
  vec2 dir = (projectionMatrix * vec4(normalize(normalMatrix * objectNormal), 0.0)).xy;
  float len = length(dir);
  if (len > 1e-5) gl_Position.xy += dir / len * uWidth * 2.0 / uViewport * gl_Position.w; // fixed px at any scale or zoom
}`;
const OUTLINE_FS = `
uniform vec3 uColor; uniform sampler2D uMap; uniform float uHasMap, uAlphaTest;
varying vec2 vUv;
void main() {
  vec4 base = uHasMap > 0.5 ? texture2D(uMap, vUv) : vec4(1.0);
  if (base.a < uAlphaTest) discard; // MASK materials: no hull around the cut-out parts
  gl_FragColor = vec4(base.rgb * uColor, 1.0);
  #include <colorspace_fragment>
}`;

// Back-face hull extruded in screen space, sharing skeleton and morph influences with its source mesh.
function outlineFor(mesh, shared) {
  smoothNormals(mesh.geometry);
  const src = mesh.material;
  const mat = new THREE.ShaderMaterial({
    vertexShader: OUTLINE_VS, fragmentShader: OUTLINE_FS, side: THREE.BackSide,
    uniforms: { uWidth: shared.uWidth, uViewport: shared.uViewport, uColor: { value: src.color.clone().multiplyScalar(OUTLINE_SHADE) },
      uMap: { value: src.map }, uHasMap: { value: src.map ? 1 : 0 }, uAlphaTest: { value: src.alphaTest || 0 } },
  });
  const hull = mesh.isSkinnedMesh ? new THREE.SkinnedMesh(mesh.geometry, mat) : new THREE.Mesh(mesh.geometry, mat);
  if (mesh.isSkinnedMesh) hull.bind(mesh.skeleton, mesh.bindMatrix);
  if (mesh.morphTargetInfluences) { hull.morphTargetInfluences = mesh.morphTargetInfluences; hull.morphTargetDictionary = mesh.morphTargetDictionary; }
  hull.frustumCulled = false; hull.userData.outline = true;
  return hull;
}

const outlineUniforms = { uWidth: { value: OUTLINE_PX }, uViewport: { value: new THREE.Vector2(1, 1) } };

// glTF weights tracks address morphs by index in each mesh's own order; rebuild them as one track per morph name,
// bound through morphTargetDictionary. Scale tracks are dropped: no clip may grow a face part.
function bindClipByName(clip, root) {
  const tracks = [];
  for (const track of clip.tracks) {
    const [node, prop] = track.name.split('.');
    if (prop === 'scale') continue;
    const mesh = prop === 'morphTargetInfluences' ? root.getObjectByName(node) : null;
    const dict = mesh?.morphTargetDictionary, n = dict ? Object.keys(dict).length : 0;
    if (!n || track.values.length !== track.times.length * n) { tracks.push(track); continue; }
    const names = Object.entries(dict).sort((a, b) => a[1] - b[1]).map(([name]) => name);
    for (const { name, values } of splitMorphValues(track.values, names)) {
      const t = new THREE.NumberKeyframeTrack(`${node}.morphTargetInfluences[${name}]`, track.times, values);
      t.setInterpolation(track.getInterpolation()); tracks.push(t);
    }
  }
  return new THREE.AnimationClip(clip.name, clip.duration, tracks, clip.blendMode);
}

const drivenMeshes = (clips) => new Set(clips.flatMap((c) => c.tracks.filter((t) => t.name.includes('.morphTargetInfluences')).map((t) => t.name.split('.')[0])));

function prepareOutfit(gltf, name) {
  const root = gltf.scene, uniforms = dissolveUniforms(), hulls = [], morphMeshes = [];
  root.updateMatrixWorld(true);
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
    // The hull is a child of its mesh so it shares the world matrix the skeleton was bound with. Head meshes carry
    // the morphs, and their lids, lashes and teeth are exactly the thin layered parts a hull spikes through.
    const outlined = !o.material.transparent && !o.morphTargetDictionary && !OUTLINE_SKIP.test(o.material.name);
    if (!LOW_TIER && outlined) { const h = outlineFor(o, outlineUniforms); o.add(h); hulls.push(h); }
  });
  const clips = gltf.animations.map((c) => bindClipByName(c, root)), driven = drivenMeshes(clips);
  const drivers = morphMeshes.filter((m) => driven.has(m.name));
  const mixer = new THREE.AnimationMixer(root), actions = new Map();
  for (const clip of clips) {
    const a = mixer.clipAction(clip);
    if (clip.name.startsWith('trans__') || clip.name.includes('__trans__')) { a.setLoop(THREE.LoopOnce, 1); a.clampWhenFinished = true; }
    a.setEffectiveWeight(0); a.play(); actions.set(clip.name, a);
  }
  return { name, gltf, root, uniforms, hulls, morphMeshes, drivers, springs: NO_SPRINGS, mixer, actions, clips: new Set(actions.keys()), box, size };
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

// home is the zoom-1 framing; anchorX() is where the model's centre sits across the canvas (a stage puts it left of its info column).
export async function mountChisaLive(root, { onChange, followEmotion = () => true, home = FRAMING.bust, anchorX = () => 0.5, onScrollHint = null, intro = false } = {}) {
  const manifest = await fetch(ASSETS + 'manifest.json').then((r) => r.json());
  const spec = manifest.models.chisa;
  const canvas = document.createElement('canvas');
  canvas.className = 'live-canvas'; canvas.tabIndex = 0;
  canvas.setAttribute('aria-label', 'Chisa: kéo để xoay, Ctrl và cuộn hoặc phím + - để phóng to');
  root.prepend(canvas);
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: !LOW_TIER, alpha: true, powerPreference: 'high-performance' });
  renderer.setPixelRatio(Math.min(devicePixelRatio || 1, MAX_DPR));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.NoToneMapping;
  const scene = new THREE.Scene(), pivot = new THREE.Group(); scene.add(pivot);
  const camera = new THREE.PerspectiveCamera(22, 1, 0.05, 50);
  const key = new THREE.DirectionalLight(0xffffff, KEY_LIGHT); key.position.set(-1.2, 2.2, 2.4); scene.add(key);
  scene.add(new THREE.HemisphereLight(0xffffff, 0x8a7f92, FILL_LIGHT));

  const loader = gltfLoader();
  const cache = new Map();
  const load = (name) => {
    if (!cache.has(name)) {
      const entry = spec.outfits[name], src = (!LOW_TIER && entry.hq) || entry.src;
      const sidecar = ASSETS + (entry.springs || src.replace(/[^/]+$/, `chisa_${name}_springs.json`));
      cache.set(name, loader.loadAsync(ASSETS + src).then((g) => Object.assign(prepareOutfit(g, name), { sidecar })));
    }
    return cache.get(name);
  };

  // Physics is a separate path: with it off no sidecar is fetched and every outfit keeps the inert NO_SPRINGS rig.
  let physicsOn = physicsWanted();
  const attachSprings = async (o) => {
    const springSpec = await loadSpringSpec(o.gltf, o.sidecar);
    if (!physicsOn || o.springs.active) return;
    o.springs = createSpringRig(o.root, springSpec, { tier: TIER });
    if (SHOW_COLLIDERS) o.springs.setDebug(true);
  };
  const detachSprings = (o) => { o.springs.restore(); o.springs.setDebug(false); o.springs = NO_SPRINGS; };

  let current = await load(spec.default), incoming = null, dissolveT = 0;
  // First view (spec 10.12): Chisa materialises through the outfit-dissolve edge, hidden until the page calls playIntro.
  const INTRO_S = 1.1;
  let introT = intro && !REDUCED ? 0 : -1, introRun = false, introDone = null;   // introT -1: no intro pending
  const setIntroDissolve = (v) => {
    const u = current.uniforms;
    u.uDissolveOn.value = v < 1 ? 1 : 0; u.uSide.value = -1; u.uSeedMode.value = 0; u.uDissolve.value = -0.05 + 1.15 * v;
  };
  const endIntro = () => { if (introT < 0) return; setIntroDissolve(1); introT = -1; introRun = false; introDone?.(); };
  if (introT === 0) setIntroDissolve(0);
  if (physicsOn) await attachSprings(current);
  pivot.add(current.root);
  const view = { yaw: 0, omega: 0, zoom: 1 };
  // Chisa has no idle turn: she faces the person talking to her, and a turning face hides the expression being shown.
  const controls = bindView(canvas, view, { idleSpeed: 0, reduced: REDUCED, limits: ZOOM_LIMITS, home: { yaw: 0, zoom: 1 }, onScrollHint });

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

  // The latest outfit the policy asked for: a request made mid-swap or mid-load is replayed when the current swap ends.
  let wantedOutfit = spec.default;
  const startOutfitSwap = async (name) => {
    wantedOutfit = name;
    const next = await load(name);
    if (physicsOn) await attachSprings(next);
    if (incoming || next === current || name !== wantedOutfit) return;
    copyClipTimes(current, next); applyWeights(next, tween.value()); next.mixer.update(0); next.springs.adopt(current.springs);
    endIntro();   // an outfit change takes over the dissolve uniforms
    incoming = next; dissolveT = 0; pivot.add(next.root);
    const seeded = current.name === 'default' && name === 'torn';
    for (const [o, side] of [[current, 1], [next, -1]]) {
      Object.assign(o.uniforms.uDissolveOn, { value: DISSOLVE_S ? 1 : 0 });
      o.uniforms.uSide.value = side; o.uniforms.uSeedMode.value = seeded ? 1 : 0; o.uniforms.uDissolve.value = -0.05;
    }
    if (!DISSOLVE_S) next.root.visible = false;
  };
  const finishOutfitSwap = () => {
    pivot.remove(current.root);
    current.uniforms.uDissolveOn.value = 0; incoming.uniforms.uDissolveOn.value = 0;
    incoming.root.visible = true;
    current = incoming; incoming = null;
    if (wantedOutfit !== current.name) startOutfitSwap(wantedOutfit);
  };

  const resize = () => {
    const w = canvas.clientWidth, h = canvas.clientHeight;
    if (!w || !h) return;
    renderer.setSize(w, h, false); camera.aspect = w / h;
    camera.setViewOffset(w, h, (0.5 - anchorX()) * w, 0, w, h);
  };
  new ResizeObserver(resize).observe(canvas); resize();

  const lerp = (x, y, t) => x + (y - x) * t;
  const frame = () => {
    const z = clamp(view.zoom, ZOOM_LIMITS.min, ZOOM_LIMITS.max), H = current.size.y;
    const [from, to, t] = z <= 1 ? [FRAMING.body, home, z * z * (3 - 2 * z)] : [home, FRAMING.face, (z - 1) / (ZOOM_LIMITS.max - 1)];
    const viewH = H * lerp(from.view, to.view, t), lookY = current.box.min.y + H * lerp(from.look, to.look, t);
    const dist = viewH / 2 / Math.tan(THREE.MathUtils.degToRad(camera.fov / 2));
    camera.position.set(0, lookY, dist); camera.lookAt(0, lookY, 0);
    const px = OUTLINE_PX * (1 - band(z, OUTLINE_FADE));
    outlineUniforms.uWidth.value = px * renderer.getPixelRatio();
    renderer.getDrawingBufferSize(outlineUniforms.uViewport.value);
    const drawn = px >= OUTLINE_MIN_PX && !incoming && introT < 0;
    for (const o of [current, incoming]) o?.hulls.forEach((h) => { h.visible = drawn; });
  };

  const leadOf = (o) => emotions && targetWeights(emotions, o.name, o.clips).label;
  // One name-keyed pose per frame, from the clip-driven meshes to every head mesh (face, eyes, lashes, brows, mouth).
  const blinker = createBlinker({ reduced: REDUCED });
  const OPEN_EYES = { weight: 0, opening: false };
  let blink = OPEN_EYES, heldBlink = null;   // heldBlink: review hook that pins one blink state for frame captures
  const poseFace = (o) => {
    const pose = readPose(o.drivers);
    const lead = leadOf(o);
    applyOutfitMorphs(pose, o.name, emotions, lead);
    applyJoyRelax(pose, emotions, lead);
    shapeFace(pose);
    composeBlink(pose, blink);
    shapeMouth(pose, emotions);
    for (const m of o.morphMeshes) writePose(m, pose);
  };

  let last = 0, visible = true, timeScale = 1;  // timeScale < 1 slows transitions for frame captures (prototype only)
  new IntersectionObserver(([e]) => { visible = e.isIntersecting; }).observe(canvas);
  const tick = (t) => {
    requestAnimationFrame(tick);
    const raw = last ? (t - last) / 1000 : 0; last = t;
    const dt = Math.min(0.05, raw) * timeScale;
    if (!visible || document.hidden) return;
    controls.tick(dt); pivot.rotation.y = view.yaw;
    if (introRun) { introT = Math.min(1, introT + dt / INTRO_S); setIntroDissolve(introT); if (introT >= 1) endIntro(); }
    if (pendingFinal && (pendingFinal.t += dt) >= pendingFinal.at) { tween.retarget(pendingFinal.weights, blendS); pendingFinal = null; }
    const weights = tween.step(dt);
    blink = heldBlink ?? (BLINK_ENABLED ? blinker.step(dt, !incoming) : OPEN_EYES);   // offscreen frames return above, so the clock pauses there too
    const shown = incoming ? [current, incoming] : [current];
    for (const o of shown) { o.springs.restore(); applyWeights(o, weights); o.mixer.update(dt); poseFace(o); }
    pivot.updateMatrixWorld(true);
    // The raw gap, not the clamped one, so a tab refocus resets the chains instead of yanking them.
    for (const o of shown) o.springs.update(raw > 0.05 ? raw : dt);
    if (incoming) {
      dissolveT += dt;
      const p = DISSOLVE_S ? dissolveT / DISSOLVE_S : dissolveT / OUTFIT_FADE_S;
      current.uniforms.uDissolve.value = incoming.uniforms.uDissolve.value = -0.05 + 1.15 * clamp(p, 0, 1);
      if (!DISSOLVE_S && p >= 0.5) { current.root.visible = false; incoming.root.visible = true; }
      if (p >= 1) finishOutfitSwap();
    }
    pivot.updateMatrixWorld(true);
    for (const o of incoming ? [current, incoming] : [current]) o.uniforms.uRootInv.value.copy(o.root.matrixWorld).invert();
    frame(); renderer.render(scene, camera);
  };
  requestAnimationFrame(tick);

  const api = {
    blinkWeight: () => blink.weight,
    holdBlink(state) { heldBlink = state ? { weight: +state.weight || 0, opening: !!state.opening } : null; },   // review hook
    freezeIntro(v) { if (introT < 0) return; introRun = false; introT = v; setIntroDissolve(v); },   // review hook for screenshots
    // Runs the first-view materialise once; reduced motion shows her at once. Resolves when she is whole.
    playIntro({ reduced = REDUCED } = {}) {
      if (introT < 0) return Promise.resolve();
      if (reduced) { endIntro(); return Promise.resolve(); }
      return new Promise((done) => { introDone = done; introRun = true; });
    },
    // Emotion updates arrive once per completed turn (tech 2.17); sliders call this too, but only turn() moves the outfit.
    setEmotions(next) { emotions = next ? { ...(emotions || {}), ...next } : null; retargetEmotion(); },
    turn() {
      const prev = memo.shown;
      memo = emotions ? selectOutfit(emotions, memo, undefined, { followEmotion: followEmotion() }) : { shown: spec.default, pending: null, held: 0 };
      if (memo.shown !== prev) startOutfitSwap(memo.shown);
      retargetEmotion();
    },
    resetView: () => controls.reset(),
    zoomBy: (step) => controls.zoomBy(step),
    setView(next) { Object.assign(view, next); },
    setTimeScale(k) { timeScale = k; },
    // Prototype inspection: every head mesh's non-zero morphs by name, and which meshes the clips drive.
    inspectMorphs: () => current.morphMeshes.map((m) => ({ mesh: m.name, material: m.material.name, driven: current.drivers.includes(m),
      morphs: Object.fromEntries(Object.entries(m.morphTargetDictionary).map(([n, i]) => [n, +m.morphTargetInfluences[i].toFixed(3)]).filter(([, v]) => v)) })),
    // Rollback switch for spring physics; remembered across reloads.
    async setPhysics(on) {
      physicsOn = !!on && !REDUCED;
      localStorage.setItem(PHYSICS_KEY, physicsOn ? 'on' : 'off');
      const loaded = await Promise.all(cache.values());
      for (const o of loaded) if (!physicsOn) detachSprings(o);
      if (physicsOn) await attachSprings(current);
    },
    physics: () => physicsOn,
    // Prototype inspection: each simulated joint's swing away from its animated rest (world units) by chain group.
    inspectSprings: () => current.springs.list().map((j) => ({ bone: j.bone.name, head: [...j.head], rest: [...j.rest], tail: [...j.state.tail], L: j.state.length })),
    inspectColliders: () => current.springs.colliders().map(({ name, shape, center, a, b, radius }) => ({ name, shape, center: [...center], a: [...a], b: [...b], radius })),
    setSpringDebug(on) { for (const p of cache.values()) p.then((o) => o.springs.setDebug(on)); },
    preload: (name) => load(name),
    state: () => ({ ...memo, label, view: { ...view }, swapping: !!incoming, weights: tween.value(),
      springs: { joints: current.springs.joints, ms: current.springs.cost(), stepMs: current.springs.stepCost() } }),
  };
  retargetEmotion();
  return api;
}
