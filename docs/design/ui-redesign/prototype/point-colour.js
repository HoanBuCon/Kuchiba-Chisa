// Pure helpers for the sampled particle stage (spec 10.8): which moving part a mesh belongs to, and the display colour
// of its points. No three.js import, so node --test covers them.

// Part ids match the baked points and the vertex shader: 0 main blade, 1 secondary blade (opens), 2 pivot, 3 tassel.
const PART_PREFIXES = Object.freeze([['blade_secondary', 1], ['pivot', 2], ['tassel', 3]]);
const TINT = 0.7;            // how far a saturated material pulls its points from white toward its own hue
// A black part still draws, as a dim red-grey rim, so the silhouette never has holes yet it does not read as a white
// object under additive blending (27/12: the Norinde black blades looked like a second, pale weapon at 0.45 grey).
const DARK_FLOOR = Object.freeze([0.3, 0.2, 0.22]);
const LUMA_GAIN = 2.2;       // sRGB luma at which a part reaches full brightness is 1 / LUMA_GAIN
const BLACK_POINT = 0.08;    // sRGB luma at or below which a texel sits on the dark floor

export function partFor(mesh) {
  for (let o = mesh; o; o = o.parent) {
    const hit = PART_PREFIXES.find(([prefix]) => (o.name || '').startsWith(prefix));
    if (hit) return hit[1];
  }
  return 0;
}

// Linear material colour -> premultiplied point colour: a light tint of the real hue that sinks toward the dark
// red-grey floor as the material gets darker. A neutral metal looks as dark as it renders, not as its grey albedo
// (the Norinde black blades have a mid-grey texture on metalness 0.75), so its luma is scaled by 1 - metalness;
// coloured lacquer keeps its brightness because the scaling fades out with saturation.
export function displayColour([r, g, b], metalness = 0) {
  const srgb = [r, g, b].map((v) => Math.pow(Math.max(0, v), 1 / 2.2));
  const hi = Math.max(...srgb), lo = Math.min(...srgb);
  if (hi <= 0) return [...DARK_FLOOR];
  const saturation = (hi - lo) / hi, mix = TINT * saturation;
  // Saturated hues brighten by their peak channel, not luma, so a deep red reads as red rather than as the dark floor.
  const luma = 0.2126 * srgb[0] + 0.7152 * srgb[1] + 0.0722 * srgb[2];
  const value = (luma + saturation * (hi - luma)) * (1 - metalness * (1 - saturation));
  const lit = Math.min(1, Math.max(0, (value - BLACK_POINT) / (1 / LUMA_GAIN - BLACK_POINT)));
  return srgb.map((v, k) => (1 - mix + mix * (v / hi)) * lit + DARK_FLOOR[k] * (1 - lit));
}

// Hinge rotation of each part for an opening `open` (radians between the blades), as the vertex shader and the metal
// view apply it: the main blade carries the tassel, so the charm can never drift away from the ring it hangs on.
export const OPEN_MAX = (37 * Math.PI) / 180;   // widest opening between the blades, from the game rig's hinge range
export const OPEN_STEP = 0.17;                  // arrow-key step of the opening, in radians

export function partAngle(part, open) {
  if (part === 2) return 0;
  return (part === 1 ? -0.5 : 0.5) * open;
}

// Sampling weight of a triangle: its area, but never less than a strip `minWidth` wide along its longest edge, so thin
// connectors (the charm cord, lever arms) get points at the cloud's spacing instead of vanishing into a gap.
export function sampleWeight(area, longestEdge, minWidth) {
  return Math.max(area, 0.5 * longestEdge * minWidth);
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
