// Live solid Kumokiri (spec 10.11, tech 2.15): PBR metal + clearcoat lit by the prefiltered env map, blade open/close
// about `pivot`, tassel sway driven by turning speed. Same yaw rule as the particle stage, with idle CCW turn.
import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { DRACOLoader } from 'three/addons/loaders/DRACOLoader.js';
import { bindView } from './view-controls.js';

const ASSETS = '/frontend/public/game-assets/';
const DRACO_PATH = new URL('./vendor/three/examples/jsm/libs/draco/gltf/', import.meta.url).href;
const QUERY = new URLSearchParams(location.search);
const REDUCED = matchMedia('(prefers-reduced-motion: reduce)').matches || QUERY.has('reduced');
const LOW_TIER = QUERY.get('tier') === 'low' || (navigator.hardwareConcurrency || 8) <= 4;
const AUTO_YAW_SPEED = THREE.MathUtils.degToRad(6);
const OPEN_ANGLE = THREE.MathUtils.degToRad(37);   // from the GLB extras: open = rotate blade_secondary by -angle about local Z
const OPEN_RATE = REDUCED ? 60 : 5;                // 1/s ease towards the open target
const TASSEL = { stiffness: 30, damping: 5, gain: 0.08, idle: 0.04 }; // spring per axis; gain couples yaw speed into swing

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

export async function mountKumokiriLive(root) {
  const canvas = document.createElement('canvas');
  canvas.className = 'live-canvas'; canvas.tabIndex = 0;
  canvas.setAttribute('aria-label', 'Kumokiri: kéo để xoay, mũi tên lên xuống để mở hoặc gập lưỡi');
  root.prepend(canvas);
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio || 1, LOW_TIER ? 1 : 2));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.NeutralToneMapping; renderer.toneMappingExposure = 1;
  const scene = new THREE.Scene();
  scene.environment = await loadEnvironment(renderer);

  const loader = new GLTFLoader().setDRACOLoader(new DRACOLoader().setDecoderPath(DRACO_PATH));
  const gltf = await loader.loadAsync(ASSETS + 'models/kumokiri/kumokiri.glb');
  const model = gltf.scene, pivot = new THREE.Group();
  if (LOW_TIER) model.traverse((o) => { if (o.isMesh && o.material.clearcoat) o.material.clearcoat = 0; });
  const box = new THREE.Box3().setFromObject(model), size = box.getSize(new THREE.Vector3()), centre = box.getCenter(new THREE.Vector3());
  model.position.sub(centre); pivot.add(model); scene.add(pivot);
  const blade = model.getObjectByName('blade_secondary'), tassel = model.getObjectByName('tassel');
  const bladeRest = blade ? blade.rotation.z : 0, tasselRest = tassel ? tassel.rotation.clone() : null;

  const camera = new THREE.PerspectiveCamera(28, 1, 0.01, 100);
  const radius = size.length() / 2;
  camera.position.set(0, radius * 0.25, radius / Math.tan(THREE.MathUtils.degToRad(14)) * 1.05); camera.lookAt(0, 0, 0);

  const view = { yaw: -0.12, omega: REDUCED ? 0 : AUTO_YAW_SPEED, zoom: 1 };
  const controls = bindView(canvas, view, { idleSpeed: AUTO_YAW_SPEED, reduced: REDUCED, wheel: false, limits: { min: 0.6, max: 1.4 }, home: { yaw: -0.12, zoom: 1 } });
  let open = 0, openTarget = 0;
  const swing = { x: 0, vx: 0, z: 0, vz: 0 };
  canvas.addEventListener('keydown', (e) => {
    if (e.key === 'ArrowUp' || e.key === 'ArrowDown') { e.preventDefault(); openTarget = e.key === 'ArrowUp' ? 1 : 0; }
  });

  const resize = () => {
    const w = canvas.clientWidth, h = canvas.clientHeight;
    if (w && h) { renderer.setSize(w, h, false); camera.aspect = w / h; camera.updateProjectionMatrix(); }
  };
  new ResizeObserver(resize).observe(canvas); resize();

  let last = 0, visible = true, clock = 0;
  new IntersectionObserver(([e]) => { visible = e.isIntersecting; }).observe(canvas);
  const tick = (t) => {
    requestAnimationFrame(tick);
    const dt = Math.min(0.05, last ? (t - last) / 1000 : 0); last = t;
    if (!visible || document.hidden) return;
    clock += dt;
    controls.tick(dt); pivot.rotation.y = view.yaw; pivot.scale.setScalar(view.zoom);
    open += (openTarget - open) * (1 - Math.exp(-dt * OPEN_RATE));
    if (blade) blade.rotation.z = bladeRest - OPEN_ANGLE * open;
    if (tassel && !REDUCED) {
      // Damped spring: turning speed pushes the tassel sideways, a faint breeze keeps it alive at rest.
      const push = -view.omega * TASSEL.gain + Math.sin(clock * 1.3) * TASSEL.idle;
      swing.vz += (-TASSEL.stiffness * (swing.z - push) - TASSEL.damping * swing.vz) * dt; swing.z += swing.vz * dt;
      swing.vx += (-TASSEL.stiffness * (swing.x - Math.sin(clock * 0.9) * TASSEL.idle * 0.5) - TASSEL.damping * swing.vx) * dt; swing.x += swing.vx * dt;
      tassel.rotation.set(tasselRest.x + swing.x, tasselRest.y, tasselRest.z + swing.z);
    }
    renderer.render(scene, camera);
  };
  requestAnimationFrame(tick);
  return {
    setOpen(v) { openTarget = v ? 1 : 0; },
    resetView: () => controls.reset(),
    state: () => ({ yaw: +view.yaw.toFixed(3), omega: +view.omega.toFixed(3), open: +open.toFixed(3) }),
  };
}
