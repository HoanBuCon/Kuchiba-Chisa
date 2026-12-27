// First-view intro state: node --test docs/design/ui-redesign/prototype/
import test from 'node:test';
import assert from 'node:assert/strict';
import { firstView, introClock, INTRO_THRESHOLD } from './intro.js';

function fakeIO() {
  const made = [];
  class IO { constructor(cb) { this.cb = cb; this.on = true; made.push(this); } observe() {} disconnect() { this.on = false; } }
  return { IO, fire: (isIntersecting, intersectionRatio) => made.forEach((o) => o.on && o.cb([{ isIntersecting, intersectionRatio }])), made };
}
const el = () => ({ dataset: {}, attrs: new Set(), hasAttribute(n) { return this.attrs.has(n); }, toggleAttribute(n, on) { on ? this.attrs.add(n) : this.attrs.delete(n); }, removeAttribute(n) { this.attrs.delete(n); } });

test('plays once, on the first entry past the threshold, never on scroll back', () => {
  const { IO, fire } = fakeIO(), section = el();
  let plays = 0;
  const fv = firstView(section, { IO, reduced: false }).onPlay(() => { plays += 1; });
  assert.equal(section.dataset.intro, 'pending');
  fire(true, INTRO_THRESHOLD / 2);
  assert.equal(plays, 0);
  fire(true, INTRO_THRESHOLD);
  fire(false, 0); fire(true, 1);
  assert.equal(plays, 1);
  assert.equal(fv.state, 'playing');
  fv.complete();
  fire(false, 0); fire(true, 1);
  assert.equal(plays, 1);
  assert.equal(section.dataset.intro, 'done');
});

test('pauses its CSS parts while off-screen mid-intro', () => {
  const { IO, fire } = fakeIO(), section = el();
  let resumed = 0;
  const fv = firstView(section, { IO, reduced: false }).onResume(() => { resumed += 1; });
  fire(true, 0.5);
  assert.equal(resumed, 0);
  fire(false, 0);
  assert.ok(section.attrs.has('data-intro-paused'));
  fire(true, 0.6);
  assert.ok(!section.attrs.has('data-intro-paused'));
  assert.equal(resumed, 1);
  fire(false, 0); fv.complete();
  assert.ok(!section.attrs.has('data-intro-paused'));
});

test('a handler added after the section was seen runs at once', () => {
  const { IO, fire } = fakeIO();
  const fv = firstView(el(), { IO, reduced: false });
  fire(true, 1);
  let got = null;
  fv.onPlay((o) => { got = o; });
  assert.deepEqual(got, { reduced: false });
});

test('reduced motion skips to the end state without observing', () => {
  const { IO, made } = fakeIO(), section = el();
  let got = null;
  firstView(section, { IO, reduced: true }).onPlay((o) => { got = o; });
  assert.equal(section.dataset.intro, 'done');
  assert.equal(made.length, 0);
  assert.deepEqual(got, { reduced: true });
});

test('the intro clock only advances with frame time and stops at 1', () => {
  const c = introClock(2);
  assert.equal(c.step(0.5), 0.25);
  assert.equal(c.step(5), 1);
});
