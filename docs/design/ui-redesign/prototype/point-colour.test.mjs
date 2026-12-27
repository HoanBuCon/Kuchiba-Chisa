// Part ids and point colours for the sampled particle stage: node --test docs/design/ui-redesign/prototype/
import test from 'node:test';
import assert from 'node:assert/strict';
import { partFor, displayColour, texelAt, partAngle, sampleWeight } from './point-colour.js';

const node = (name, parent = null) => ({ name, parent });

test('meshes take the part id of their nearest named ancestor', () => {
  assert.equal(partFor(node('blade_secondary_2', node('blade_secondary'))), 1);
  assert.equal(partFor(node('pivot_needle_3', node('pivot_needle'))), 2);
  assert.equal(partFor(node('tassel_3', node('tassel'))), 3);
  assert.equal(partFor(node('blade_main_4', node('blade_main'))), 0);
  assert.equal(partFor(node('tacet_mark')), 0);
});

test('red blades tint red, grey stays neutral, black stays dim but visible', () => {
  const [r, g, b] = displayColour([0.55, 0.005, 0.045]);
  assert.ok(r > g * 1.8 && r > b, 'red stays red');
  const grey = displayColour([0.8, 0.8, 0.8]);
  assert.ok(Math.abs(grey[0] - grey[2]) < 1e-9, 'neutral stays neutral');
  const black = displayColour([0.004, 0.004, 0.005]);
  assert.ok(black.every((v) => v >= 0.18 && v < 0.36), 'black parts keep a dim silhouette, darker than grey');
  assert.ok(black[0] > black[1], 'and lean red-grey rather than white');
});

// 2x1 sRGB image: pure red then pure white.
const strip = { width: 2, height: 1, data: Uint8ClampedArray.from([255, 0, 0, 255, 255, 255, 255, 255]) };

test('texture lookups return linear colour at texel centres and blend between them', () => {
  assert.deepEqual(texelAt(strip, 0.25, 0.5).map((v) => +v.toFixed(6)), [1, 0, 0]);
  assert.deepEqual(texelAt(strip, 0.75, 0.5).map((v) => +v.toFixed(6)), [1, 1, 1]);
  const mid = texelAt(strip, 0.5, 0.5);
  assert.ok(Math.abs(mid[1] - 0.5) < 1e-9, 'halfway between texel centres mixes evenly in linear light');
});

test('UVs outside 0..1 wrap like the GPU repeat mode', () => {
  assert.deepEqual(texelAt(strip, 1.25, 0.5), texelAt(strip, 0.25, 0.5));
  assert.deepEqual(texelAt(strip, -0.75, 7.5), texelAt(strip, 0.25, 0.5));
});

test('the tassel turns with the main blade and the dial stays put at any opening', () => {
  for (const open of [0, 0.3, 0.66]) {
    assert.equal(partAngle(3, open), partAngle(0, open), 'charm follows the ring it hangs on');
    assert.equal(partAngle(2, open), 0);
    assert.ok(Math.abs(partAngle(0, open) - partAngle(1, open) - open) < 1e-12, 'blades part by exactly `open`');
  }
});

test('thin triangles weigh at least a strip of the minimum width, broad ones keep their area', () => {
  assert.equal(sampleWeight(1e-6, 0.04, 0.004), 0.5 * 0.04 * 0.004);
  assert.equal(sampleWeight(0.01, 0.2, 0.004), 0.01);
});

test('a neutral metal draws near the dark floor while red lacquer and bright trim stay lit', () => {
  const grey = [0.16, 0.16, 0.16];   // linear value of the black blades' mid-grey albedo (sRGB luma about 0.44)
  const blade = displayColour(grey, 0.75), matte = displayColour(grey, 0);
  assert.ok(Math.max(...blade) < 0.4 && blade[0] > blade[1], 'black blade reads as a dark red-grey rim');
  assert.ok(Math.min(...matte) > 0.8, 'the same grey on a non-metal stays light');
  const lacquer = displayColour([0.6, 0.01, 0.02], 0.55);
  assert.ok(lacquer[0] > 0.55 && lacquer[0] > lacquer[1] * 1.6, 'red lacquer keeps its hue and brightness');
  assert.ok(Math.min(...displayColour([0.5, 0.5, 0.5], 0.75)) > 0.4, 'bright trim lines on the blade stay visible');
});
