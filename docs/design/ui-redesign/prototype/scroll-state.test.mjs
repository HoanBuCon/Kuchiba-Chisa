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

const { railProgress, readingLine } = globalThis.ScrollState;

test('the rail fill ends exactly at the reading line and moves continuously', () => {
  const at = (trackTop) => railProgress({ trackTop, trackHeight: 1000, line: 450, markers: [] }).fill;
  assert.equal(at(450), 0);
  assert.equal(at(-50), 0.5);
  assert.ok(Math.abs(at(-51) - at(-50) - 0.001) < 1e-9);   // one scroll pixel moves the fill by one pixel, no step
  assert.equal(at(-600), 1);
});

test('markers count as reached once the fill passes them; the current step is the last reached', () => {
  assert.deepEqual(railProgress({ trackTop: 0, trackHeight: 3000, line: 450, markers: [300, 1400, 2500] }), { fill: 0.15, reached: 1, current: 0 });
  assert.equal(railProgress({ trackTop: -1000, trackHeight: 3000, line: 450, markers: [-700, 400, 1500] }).current, 1);
  assert.equal(railProgress({ trackTop: 600, trackHeight: 3000, line: 450, markers: [900] }).current, 0);
});

test('the reading line is the middle of the visible part, below a pinned stage on phones', () => {
  assert.equal(readingLine(900), 450);
  assert.equal(readingLine(812, 510), 661);
  assert.equal(readingLine(800, 2000), 800);
});
