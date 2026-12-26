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
