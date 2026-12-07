// R6-05a: v2 is the default and CORE_RAG_CHAT_V2=false is the one-variable rollback to v1.
import assert from 'node:assert/strict';
import test from 'node:test';

process.env.DISCORD_TOKEN ??= 'test-placeholder';
process.env.DISCORD_CLIENT_ID ??= 'test-placeholder';
process.env.DATABASE_URL ??= 'postgres://test-placeholder';
process.env.CORE_RAG_WORKLOAD_JWT_SECRET ??= 'test-placeholder';

const { parseFlagDefaultOn } = await import('../src/config/env.js');

test('an unset or empty flag keeps v2 on', () => {
  assert.equal(parseFlagDefaultOn(undefined), true);
  assert.equal(parseFlagDefaultOn(''), true);
  assert.equal(parseFlagDefaultOn('true'), true);
});

test('an explicit false-like value rolls back to v1', () => {
  for (const value of ['false', 'FALSE', ' false ', '0', 'off', 'no']) {
    assert.equal(parseFlagDefaultOn(value), false, value);
  }
});
