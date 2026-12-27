import { test } from 'node:test';
import assert from 'node:assert/strict';
import { zoomKeyLabel } from './zoom-ui.js';

test('Apple platforms name the Command key, every other platform Ctrl', () => {
  assert.equal(zoomKeyLabel('MacIntel'), '⌘');
  assert.equal(zoomKeyLabel('iPad'), '⌘');
  assert.equal(zoomKeyLabel('Win32'), 'Ctrl');
  assert.equal(zoomKeyLabel(''), 'Ctrl');
});
