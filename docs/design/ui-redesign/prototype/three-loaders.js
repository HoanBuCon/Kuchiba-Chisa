// One GLTF + Draco loader per page, so the Draco worker and WASM decoder load once for every live model.
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { DRACOLoader } from 'three/addons/loaders/DRACOLoader.js';

const DRACO_PATH = new URL('./vendor/three/examples/jsm/libs/draco/gltf/', import.meta.url).href; // same-origin (Q25)
let loader = null;

export function gltfLoader() {
  if (!loader) loader = new GLTFLoader().setDRACOLoader(new DRACOLoader().setDecoderPath(DRACO_PATH));
  return loader;
}
