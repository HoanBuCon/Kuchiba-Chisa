// Kumokiri source switch: node --test docs/design/ui-redesign/prototype/
import test from 'node:test';
import assert from 'node:assert/strict';
import { kumokiriSrc, KUMOKIRI_SOURCES } from './kumokiri-source.js';

test('the game mesh is the default and the procedural build stays reachable', () => {
  assert.equal(kumokiriSrc(''), KUMOKIRI_SOURCES.game);
  assert.equal(kumokiriSrc('?marks=2&kumo=procedural'), KUMOKIRI_SOURCES.procedural);
  assert.equal(kumokiriSrc('?kumo=other'), KUMOKIRI_SOURCES.game);
});
