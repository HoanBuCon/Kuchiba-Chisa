import assert from 'node:assert/strict';
import test from 'node:test';

import { buildPoolSsl, resolveSslMode } from '../src/database/ssl.js';

test('ssl defaults to disabled on the private network', () => {
  assert.equal(resolveSslMode(undefined, undefined), 'disable');
  assert.equal(buildPoolSsl({ mode: 'disable', caFile: '' }), undefined);
});

test('verify-full verifies the server against the configured CA', () => {
  const ssl = buildPoolSsl({ mode: 'verify-full', caFile: '/ca.pem' }, (path) => `pem:${path}`);
  assert.deepEqual(ssl, { rejectUnauthorized: true, ca: 'pem:/ca.pem' });
});

test('verify-full without a CA file fails closed', () => {
  assert.throws(() => buildPoolSsl({ mode: 'verify-full', caFile: '' }), /DATABASE_SSL_CA_FILE/);
});

test('unknown modes and the legacy unverified flag are rejected', () => {
  assert.throws(() => resolveSslMode('require', undefined), /Unsupported DATABASE_SSL_MODE/);
  assert.throws(() => resolveSslMode(undefined, 'true'), /DATABASE_SSL is removed/);
  assert.equal(resolveSslMode(undefined, 'false'), 'disable');
});

test('no code path disables certificate verification', async () => {
  const { readFileSync } = await import('node:fs');
  const source = readFileSync(new URL('../src/database/pool.js', import.meta.url), 'utf8');
  assert.doesNotMatch(source, /rejectUnauthorized:\s*false/);
});
