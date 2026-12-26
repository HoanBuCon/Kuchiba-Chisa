// Part ids and point colours for the sampled particle stage: node --test docs/design/ui-redesign/prototype/
import test from 'node:test';
import assert from 'node:assert/strict';
import { partFor, displayColour } from './point-colour.js';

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
  assert.ok(black.every((v) => v >= 0.45 && v < 0.65), 'black parts keep the silhouette');
});
