// Live solid Kumokiri (spec 10.11, tech 2.15): PBR metal + clearcoat lit by the prefiltered env map, both blades open
// symmetrically about the hinge exactly as the particle shader does, tassel sway driven by turning speed. Same yaw rule as the particle stage, with idle CCW turn.
import * as THREE from 'three';
import { gltfLoader } from './three-loaders.js';
import { bindView } from './view-controls.js';
import { kumokiriSrc } from './kumokiri-source.js';
import { partFor, partAngle, OPEN_MAX, OPEN_STEP } from './point-colour.js';
import { snipGesture, initialGesture, createBlades } from './snip.js';

const ASSETS = '/frontend/public/game-assets/';
const QUERY = new URLSearchParams(location.search);
const REDUCED = matchMedia('(prefers-reduced-motion: reduce)').matches || QUERY.has('reduced');
const LOW_TIER = QUERY.get('tier') === 'low' || (navigator.hardwareConcurrency || 8) <= 4;
const AUTO_YAW_SPEED = THREE.MathUtils.degToRad(6);
const TASSEL = { stiffness: 30, damping: 5, gain: 0.08, idle: 0.04 }; // spring per axis; gain couples yaw speed into swing
// Studio rig for the in-stage material view (round 9): warm key top-left, Chisa-red rim from the stage's lit corner, cool fill.
const LIGHTS = { key: 2.4, rim: 3.2, fill: 0.6, rimColour: '#FF3B53', fillColour: '#8C9CFF' };

async function loadEnvironment(renderer) {
  const pmrem = new THREE.PMREMGenerator(renderer);
  try {
    if (LOW_TIER) throw new Error('low tier uses the LDR map');
    const mod = await import('three/addons/loaders/HDRLoader.js').catch(() => import('three/addons/loaders/RGBELoader.js'));
    const Loader = mod.HDRLoader || mod.RGBELoader;
    const hdr = await new Loader().loadAsync(ASSETS + 'models/kumokiri/kumokiri_env.hdr');
    hdr.mapping = THREE.EquirectangularReflectionMapping;
    return pmrem.fromEquirectangular(hdr).texture;
  } catch {
    const ldr = await new THREE.TextureLoader().loadAsync(ASSETS + 'models/kumokiri/kumokiri_env.webp');
    ldr.mapping = THREE.EquirectangularReflectionMapping; ldr.colorSpace = THREE.SRGBColorSpace;
    return pmrem.fromEquirectangular(ldr).texture;
  } finally { pmrem.dispose(); }
}

// staging (optional) matches the particle stage pose: roll in the picture plane, camera elevation, and the model's
// half-length as a fraction of min(width, height), so switching between the two views does not jump.
export async function mountKumokiriLive(root, { staging = null, rimSide = 1, zoomLimits = { min: 0.6, max: 1.4 }, onScrollHint = null } = {}) {
  const canvas = document.createElement('canvas');
  canvas.className = 'live-canvas'; canvas.tabIndex = 0;
  canvas.setAttribute('aria-label', 'Kumokiri: bấm để cắt, giữ để khép lưỡi, kéo để xoay, mũi tên lên xuống để mở hoặc gập lưỡi');
  root.prepend(canvas);
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio || 1, LOW_TIER ? 1 : 2));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.NeutralToneMapping; renderer.toneMappingExposure = 1;
  const scene = new THREE.Scene();
  scene.environment = await loadEnvironment(renderer);

  const loader = gltfLoader();
  const gltf = await loader.loadAsync(ASSETS + kumokiriSrc(location.search));
  const model = gltf.scene, pivot = new THREE.Group(), tilt = new THREE.Group();
  if (LOW_TIER) model.traverse((o) => { if (o.isMesh && o.material.clearcoat) o.material.clearcoat = 0; });
  const box = new THREE.Box3().setFromObject(model), size = box.getSize(new THREE.Vector3()), centre = box.getCenter(new THREE.Vector3());
  model.position.sub(centre); tilt.add(model); tilt.rotation.z = staging?.roll ?? 0; pivot.add(tilt); scene.add(pivot);
  const halfLength = Math.max(size.x, size.y) / 2;
  if (staging?.shift) tilt.position.set(staging.shift[0] * halfLength, staging.shift[1] * halfLength, 0);
  if (staging) {
    const key = new THREE.DirectionalLight('#FFF4E8', LIGHTS.key); key.position.set(-1.5, 2.2, 2.0);
    const rim = new THREE.DirectionalLight(LIGHTS.rimColour, LIGHTS.rim); rim.position.set(2.2 * rimSide, -1.4, -1.8);
    const fill = new THREE.DirectionalLight(LIGHTS.fillColour, LIGHTS.fill); fill.position.set(-2.0 * rimSide, 0.6, 1.2);
    scene.add(key, rim, fill);
  }
  const tassel = model.getObjectByName('tassel'), tasselRest = tassel ? tassel.rotation.clone() : null;
  const hinge = model.getObjectByName('pivot')?.position.clone() ?? new THREE.Vector3();
  const moving = ['blade_main', 'blade_secondary', 'tassel'].map((n) => model.getObjectByName(n)).filter(Boolean)
    .map((obj) => ({ obj, part: partFor(obj), arm: obj.position.clone().sub(hinge), restZ: obj.rotation.z }));
  const swingOf = { z: 0 };
  // Each part turns about the hinge by the shader's angle; the tassel rides on the main blade, so its cord stays on the ring.
  const pose = (open) => moving.forEach(({ obj, part, arm, restZ }) => {
    const a = partAngle(part, open), c = Math.cos(a), s = Math.sin(a);
    obj.position.set(hinge.x + arm.x * c - arm.y * s, hinge.y + arm.x * s + arm.y * c, hinge.z + arm.z);
    obj.rotation.z = restZ + a + (obj === tassel ? swingOf.z : 0);
  });

  const camera = new THREE.PerspectiveCamera(28, 1, 0.01, 100);
  const radius = size.length() / 2;
  camera.position.set(0, radius * 0.25, radius / Math.tan(THREE.MathUtils.degToRad(14)) * 1.05); camera.lookAt(0, 0, 0);
  const frame = (w, h) => {
    if (!staging) return;
    // Half-length on screen = staging.fill * min(w, h) px; the vertical half-FOV maps h / 2 px to d * tan(fov / 2).
    // With the stage's eye distance the FOV follows from the fill; without it the FOV stays and the distance follows.
    const tanHalf = Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)), px = 2 * staging.fill * Math.min(w, h);
    const d = staging.distance ? staging.distance * halfLength : (halfLength * h) / (px * tanHalf);
    if (staging.distance) { camera.fov = THREE.MathUtils.radToDeg(2 * Math.atan((halfLength * h) / (px * d))); camera.updateProjectionMatrix(); }
    camera.position.set(0, Math.sin(staging.elevation) * d, Math.cos(staging.elevation) * d); camera.lookAt(0, 0, 0);
  };

  const view = { yaw: -0.12, omega: REDUCED ? 0 : AUTO_YAW_SPEED, zoom: 1 };
  const controls = bindView(canvas, view, { idleSpeed: AUTO_YAW_SPEED, reduced: REDUCED, limits: zoomLimits, home: { yaw: -0.12, zoom: 1 }, onScrollHint });
  let open = 0, openTarget = 0;
  const blades = createBlades(0, { reduced: REDUCED });
  const swing = { x: 0, vx: 0, z: 0, vz: 0 };
  canvas.addEventListener('keydown', (e) => {
    if (e.key === 'ArrowUp' || e.key === 'ArrowDown') { e.preventDefault(); openTarget = Math.max(0, Math.min(OPEN_MAX, openTarget + (e.key === 'ArrowUp' ? OPEN_STEP : -OPEN_STEP))); }
  });
  bindSnip(canvas, { hits: (x, y) => hitsModel(x, y), blades });

  // Only a press on the scissors themselves may snip: a ray from the pointer through the current camera.
  const raycaster = new THREE.Raycaster(), ndc = new THREE.Vector2();
  function hitsModel(clientX, clientY) {
    const r = canvas.getBoundingClientRect();
    ndc.set(((clientX - r.left) / r.width) * 2 - 1, -((clientY - r.top) / r.height) * 2 + 1);
    raycaster.setFromCamera(ndc, camera);
    return raycaster.intersectObject(model, true).length > 0;
  }

  const resize = () => {
    const w = canvas.clientWidth, h = canvas.clientHeight;
    if (w && h) { renderer.setSize(w, h, false); camera.aspect = w / h; camera.updateProjectionMatrix(); frame(w, h); }
  };
  new ResizeObserver(resize).observe(canvas); resize();

  let last = 0, visible = true, clock = 0, active = true;
  new IntersectionObserver(([e]) => { visible = e.isIntersecting; }).observe(canvas);
  const tick = (t) => {
    requestAnimationFrame(tick);
    const dt = Math.min(0.05, last ? (t - last) / 1000 : 0); last = t;
    if (!visible || !active || document.hidden) return;
    clock += dt;
    controls.tick(dt); pivot.rotation.y = view.yaw; pivot.scale.setScalar(view.zoom);
    open = blades.step(dt, openTarget);
    if (tassel && !REDUCED) {
      // Damped spring: turning speed pushes the tassel sideways, a faint breeze keeps it alive at rest.
      const push = -view.omega * TASSEL.gain + Math.sin(clock * 1.3) * TASSEL.idle;
      swing.vz += (-TASSEL.stiffness * (swing.z - push) - TASSEL.damping * swing.vz) * dt; swing.z += swing.vz * dt;
      swing.vx += (-TASSEL.stiffness * (swing.x - Math.sin(clock * 0.9) * TASSEL.idle * 0.5) - TASSEL.damping * swing.vx) * dt; swing.x += swing.vx * dt;
      tassel.rotation.x = tasselRest.x + swing.x; swingOf.z = swing.z;
    }
    pose(open);
    renderer.render(scene, camera);
  };
  requestAnimationFrame(tick);
  return {
    setOpen(v) { openTarget = Math.max(0, Math.min(OPEN_MAX, v)); },
    // The stage hands over yaw and opening (radians, same as its uOpen) so the switch shows the same pose, no ease.
    setPose({ yaw, open: o, zoom = view.zoom }) { view.yaw = yaw; view.zoom = zoom; open = openTarget = Math.max(0, Math.min(OPEN_MAX, o)); blades.jump(open); pose(open); },
    zoomBy: (step) => controls.zoomBy(step),
    setActive(v) { active = v; if (v) { last = 0; resize(); } },
    resetView: () => controls.reset(),
    state: () => ({ yaw: +view.yaw.toFixed(3), omega: +view.omega.toFixed(3), open: +open.toFixed(3), rest: +openTarget.toFixed(3), blades: blades.mode, zoom: +view.zoom.toFixed(3) }),
  };
}

// Pointer, touch and keyboard (Space or Enter on the focused stage) feed the snip gesture; its commands drive the blades.
// Rotation keeps its own handlers (bindView), so a drag past the move threshold only turns the model.
function bindSnip(canvas, { hits, blades }) {
  let gesture = initialGesture, pointerId = null, frame = 0;
  const run = (event) => {
    const { state, command } = snipGesture(gesture, event);
    gesture = state;
    if (command === 'snip') blades.close(true);
    if (command === 'close') blades.close();
    if (command === 'open') blades.open();
    if (gesture.phase === 'pending' && !frame) frame = requestAnimationFrame(holdClock);
  };
  // The hold is a time threshold, so a frame clock ticks the gesture while a press is still pending.
  const holdClock = (t) => { frame = 0; run({ type: 'tick', t }); };
  canvas.addEventListener('pointerdown', (e) => {
    if (pointerId !== null) { run({ type: 'cancel' }); pointerId = null; return; }   // a second finger is a pinch
    pointerId = e.pointerId;
    run({ type: 'down', t: e.timeStamp, x: e.clientX, y: e.clientY, hit: hits(e.clientX, e.clientY) });
  });
  canvas.addEventListener('pointermove', (e) => { if (e.pointerId === pointerId) run({ type: 'move', x: e.clientX, y: e.clientY }); });
  canvas.addEventListener('pointerup', (e) => { if (e.pointerId === pointerId) { run({ type: 'up', t: e.timeStamp }); pointerId = null; } });
  canvas.addEventListener('pointercancel', (e) => { if (e.pointerId === pointerId) { run({ type: 'cancel' }); pointerId = null; } });
  const isSnipKey = (e) => e.key === ' ' || e.key === 'Enter';
  canvas.addEventListener('keydown', (e) => {
    if (!isSnipKey(e)) return;
    e.preventDefault();
    if (!e.repeat) run({ type: 'down', t: e.timeStamp, x: 0, y: 0, hit: true });
  });
  canvas.addEventListener('keyup', (e) => { if (isSnipKey(e)) run({ type: 'up', t: e.timeStamp }); });
  canvas.addEventListener('blur', () => run({ type: 'cancel' }));
}
