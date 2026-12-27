// Spring-bone integrator: node --test docs/design/ui-redesign/prototype/
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  SPRING_DEFAULTS, STEP_S, SUBSTEPS, RESET_DT_S, MAX_STEPS,
  vec, createJoint, stepJoint, collide, createClock, parseSpringSpec, chainsForTier, idleWind, WIND, endOffset,
} from './spring-bones.js';

const h = STEP_S / SUBSTEPS;
const params = (o = {}) => ({ ...SPRING_DEFAULTS, gravity: 0, wind: 0, ...o });
const angle = (a, b) => Math.acos(Math.min(1, Math.max(-1, a[0] * b[0] + a[1] * b[1] + a[2] * b[2])));
const run = (joint, head, rest, p, steps, colliders = [], external = null) => {
  const dir = vec();
  for (let i = 0; i < steps * SUBSTEPS; i += 1) stepJoint(joint, head, rest, p, colliders, h, external, dir);
  return dir;
};

test('a displaced joint settles back to rest without gravity', () => {
  const head = vec(0, 0, 0), rest = vec(0, -1, 0), j = createJoint(head, rest, 0.1);
  j.tail.set([0.05, -0.0866, 0]); j.prev.set([0.08, -0.06, 0]);    // swung out and moving
  const dir = run(j, head, rest, params(), 600);
  assert.ok(angle(dir, rest) < 1e-3, `rest error ${angle(dir, rest)}`);
  const speed = Math.hypot(j.tail[0] - j.prev[0], j.tail[1] - j.prev[1], j.tail[2] - j.prev[2]);
  assert.ok(speed < 1e-6, 'it comes to a stop');
});

test('the bone length is preserved and nothing blows up under a violent impulse', () => {
  const head = vec(0, 1, 0), rest = vec(1, 0, 0), j = createJoint(head, rest, 0.05);
  j.prev.set([50, -40, 30]);                                       // absurd previous position = huge velocity
  for (let i = 0; i < 2000; i += 1) {
    const dir = run(j, head, rest, params({ gravity: 1 }), 1);
    assert.ok(dir.every(Number.isFinite));
    const l = Math.hypot(j.tail[0] - head[0], j.tail[1] - head[1], j.tail[2] - head[2]);
    assert.ok(Math.abs(l - 0.05) < 1e-9);
    assert.ok(angle(dir, rest) <= (SPRING_DEFAULTS.maxAngleDeg * Math.PI) / 180 + 1e-9, 'the swing stays clamped');
  }
});

test('gravity bends a horizontal bone to a steady droop below the clamp', () => {
  const head = vec(), rest = vec(1, 0, 0), j = createJoint(head, rest, 0.1);
  const dir = run(j, head, rest, params({ gravity: 1 }), 900);
  const droop = angle(dir, rest);
  assert.ok(dir[1] < 0 && droop > 0.01 && droop <= (SPRING_DEFAULTS.maxAngleDeg * Math.PI) / 180 + 1e-9, `droop ${droop}`);
  const again = run(j, head, rest, params({ gravity: 1 }), 60);
  assert.ok(Math.abs(angle(again, rest) - droop) < 1e-6, 'and stays there');
});

test('a moving head drags the tail behind it, then it recovers', () => {
  const head = vec(), rest = vec(0, -1, 0), j = createJoint(head, rest, 0.1), dir = vec();
  for (let i = 0; i < 20; i += 1) { head[0] += 0.01; for (let s = 0; s < SUBSTEPS; s += 1) stepJoint(j, head, rest, params(), [], h, null, dir); }
  assert.ok(dir[0] < -0.05, 'the tail lags opposite the motion');
  run(j, head, rest, params(), 600);
  assert.ok(angle(run(j, head, rest, params(), 1), rest) < 1e-3);
});

test('sphere and capsule colliders push the tail out', () => {
  const tail = vec(0, 0.05, 0);
  collide(tail, { shape: 'sphere', center: vec(), radius: 0.1 }, 0.01);
  assert.ok(Math.abs(Math.hypot(...tail) - 0.11) < 1e-9);
  const t2 = vec(0.5, 0.02, 0);
  collide(t2, { shape: 'capsule', a: vec(0, 0, 0), b: vec(1, 0, 0), radius: 0.05 }, 0);
  assert.ok(Math.abs(t2[1] - 0.05) < 1e-9 && t2[0] === 0.5);
});

test('a bone resting into a collider settles outside it', () => {
  const head = vec(0, 0.2, 0), rest = vec(0, -1, 0), j = createJoint(head, rest, 0.1);
  const body = [{ shape: 'sphere', center: vec(0, 0.1, 0.04), radius: 0.03 }];
  run(j, head, rest, params(), 600, body);
  const gap = Math.hypot(j.tail[0], j.tail[1] - 0.1, j.tail[2] - 0.04);
  assert.ok(gap >= (0.03 + SPRING_DEFAULTS.hitRadius) * 0.995, `gap ${gap}`);
});

test('the clock runs fixed steps, caps catch-up, and resets after a long gap', () => {
  const clock = createClock();
  assert.deepEqual(clock.advance(STEP_S * 2.5), { steps: 2, reset: false });
  assert.deepEqual(clock.advance(STEP_S * 0.6), { steps: 1, reset: false }, 'the remainder carries over');
  assert.equal(clock.advance(RESET_DT_S * 0.99).steps, MAX_STEPS);
  assert.deepEqual(clock.advance(RESET_DT_S + 0.01), { steps: 0, reset: true });
  assert.deepEqual(clock.advance(Number.NaN), { steps: 0, reset: true });
});

test('specs without chains mean no physics; the weak tier keeps only essential chains', () => {
  assert.equal(parseSpringSpec(null), null);
  assert.equal(parseSpringSpec({ chains: [] }), null);
  const spec = parseSpringSpec({
    colliders: [{ name: 'head', bone: 'Bip001Head', radius: 0.09 }, { name: 'hip', bone: 'Bip001Pelvis', offset: [0, 0, 0], tail: [0, 0.1, 0], radius: 0.1 }],
    chains: [{ name: 'hair', bones: ['a', 'b'], essential: true }, { name: 'skirt', root: 's1', stiffness: 2 }],
  });
  assert.equal(spec.colliders[1].shape, 'capsule');
  assert.deepEqual(spec.chains[1].colliders, ['head', 'hip'], 'chains collide with every collider unless listed');
  assert.equal(spec.chains[1].stiffness, 2);
  assert.equal(spec.chains[1].drag, SPRING_DEFAULTS.drag);
  assert.deepEqual(chainsForTier(spec, 'high').map((c) => c.name), ['hair', 'skirt']);
  assert.deepEqual(chainsForTier(spec, 'low').map((c) => c.name), ['hair']);
});

test('the idle wind stays faint, bounded and zero-mean', () => {
  let sum = 0, n = 0;
  for (let t = 0; t < 600; t += 0.05) { const w = idleWind(t); assert.ok(Math.hypot(...w) <= WIND.amplitude + 1e-9); sum += w[0]; n += 1; }
  assert.ok(Math.abs(sum / n) < 0.01 * WIND.amplitude, 'no steady push off the clip pose');
});

test('chain roots follow the clip by default', () => {
  assert.equal(parseSpringSpec({ chains: [{ root: 'a' }] }).chains[0].fixedRoots, 1);
});

test('an end bone without a child takes its tail from the rest axis and the incoming segment', () => {
  assert.deepEqual(endOffset([0, 2, 0], 3), [0, 3, 0]);
  assert.equal(endOffset(undefined, 3), null);
  assert.equal(endOffset([0, 0, 0], 3), null);
  assert.equal(endOffset([0, 1, 0], 0), null);
});
