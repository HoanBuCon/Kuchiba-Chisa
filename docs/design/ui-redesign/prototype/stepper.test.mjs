import { test } from 'node:test';
import assert from 'node:assert/strict';
import { stepperView } from './stepper.js';

test('nothing chosen shows 0/N and no current dash', () => {
  assert.deepEqual(stepperView({ index: -1, total: 3 }), { position: 0, total: 3, dashes: ['todo', 'todo', 'todo'] });
});

test('steps before the current one are done', () => {
  assert.deepEqual(stepperView({ index: 2, total: 4 }).dashes, ['done', 'done', 'current', 'todo']);
  assert.equal(stepperView({ index: 2, total: 4 }).position, 3);
});

test('an out-of-range index is treated as nothing chosen', () => {
  assert.equal(stepperView({ index: 7, total: 2 }).position, 0);
  assert.deepEqual(stepperView({ index: 1.5, total: 2 }).dashes, ['todo', 'todo']);
});
