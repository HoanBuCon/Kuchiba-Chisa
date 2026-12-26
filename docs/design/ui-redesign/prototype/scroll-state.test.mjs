// Selection tests for the rail gauge: node --test docs/design/ui-redesign/prototype/
import test from 'node:test';
import assert from 'node:assert/strict';
await import('./scroll-state.js');
const { activeSection } = globalThis.ScrollState;

const view = { viewH: 900, docH: 3000 };

test('first section at the top of the page', () => {
  assert.equal(activeSection([0, 900, 2400], { ...view, scrollY: 0 }), 0);
});

test('a section is current once its top passes the probe line', () => {
  assert.equal(activeSection([-600, 361, 1800], { ...view, scrollY: 600 }), 0);
  assert.equal(activeSection([-600, 360, 1800], { ...view, scrollY: 600 }), 1);
});

test('the last section wins at max scroll even if its top never reaches the probe', () => {
  // the last section is short: at max scroll (2100) its top sits at 400, below the 360 px probe line
  assert.equal(activeSection([-2100, -1200, 400], { ...view, scrollY: 2100 }), 2);
  assert.equal(activeSection([-2099, -1199, 401], { ...view, scrollY: 2099.5 }), 2);
  assert.equal(activeSection([-2000, -1100, 500], { ...view, scrollY: 2000 }), 1);
});

test('the first section wins at the very top even if the next one is already past the probe', () => {
  assert.equal(activeSection([0, 300, 1500], { ...view, scrollY: 0 }), 0);
  assert.equal(activeSection([-40, 260, 1460], { ...view, scrollY: 40 }), 1);
});

test('no sections gives -1', () => {
  assert.equal(activeSection([], { ...view, scrollY: 0 }), -1);
});
