// Pure helpers for the sampled particle stage (spec 10.8): which moving part a mesh belongs to, and the display colour
// of its points. No three.js import, so node --test covers them.

// Part ids match the baked points and the vertex shader: 0 main blade, 1 secondary blade (opens), 2 pivot, 3 tassel.
const PART_PREFIXES = Object.freeze([['blade_secondary', 1], ['pivot', 2], ['tassel', 3]]);
const TINT = 0.7;            // how far a saturated material pulls its points from white toward its own hue
const DIM_FLOOR = 0.45;      // a black part still draws at this brightness so the silhouette never has holes
const LUMA_GAIN = 2.2;       // sRGB luma at which a part reaches full brightness is 1 / LUMA_GAIN

export function partFor(mesh) {
  for (let o = mesh; o; o = o.parent) {
    const hit = PART_PREFIXES.find(([prefix]) => (o.name || '').startsWith(prefix));
    if (hit) return hit[1];
  }
  return 0;
}

// Linear material colour -> premultiplied point colour: a light tint of the real hue, dimmer for dark materials.
export function displayColour([r, g, b]) {
  const srgb = [r, g, b].map((v) => Math.pow(Math.max(0, v), 1 / 2.2));
  const hi = Math.max(...srgb), lo = Math.min(...srgb);
  if (hi <= 0) return [DIM_FLOOR, DIM_FLOOR, DIM_FLOOR];
  const saturation = (hi - lo) / hi, mix = TINT * saturation;
  const luma = 0.2126 * srgb[0] + 0.7152 * srgb[1] + 0.0722 * srgb[2];
  const bright = DIM_FLOOR + (1 - DIM_FLOOR) * Math.min(1, luma * LUMA_GAIN);
  return srgb.map((v) => (1 - mix + mix * (v / hi)) * bright);
}

const srgbToLinear = (c) => (c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4));
const wrap = (x, n) => ((x % n) + n) % n;

// Linear colour of an 8-bit sRGB RGBA image at a glTF UV (origin top-left, repeat wrap), bilinearly filtered, so a
// game texture with no flat material colour still gives each point the colour of the surface it sits on.
export function texelAt({ data, width, height }, u, v) {
  const x = u * width - 0.5, y = v * height - 0.5, x0 = Math.floor(x), y0 = Math.floor(y), fx = x - x0, fy = y - y0;
  const out = [0, 0, 0];
  for (const [dx, dy, w] of [[0, 0, (1 - fx) * (1 - fy)], [1, 0, fx * (1 - fy)], [0, 1, (1 - fx) * fy], [1, 1, fx * fy]]) {
    const i = (wrap(y0 + dy, height) * width + wrap(x0 + dx, width)) * 4;
    for (let k = 0; k < 3; k += 1) out[k] += w * srgbToLinear(data[i + k] / 255);
  }
  return out;
}
