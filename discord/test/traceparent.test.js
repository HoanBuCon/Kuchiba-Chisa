// Every Core request carries a fresh W3C traceparent, and a retry keeps it (MON-016).
import assert from 'node:assert/strict';
import test from 'node:test';

const { CoreRagClient, createTraceparent, traceIdOf } = await import(
  '../src/services/coreRagClient.js'
);

const FORMAT = /^00-[0-9a-f]{32}-[0-9a-f]{16}-01$/;

test('a traceparent has the W3C format and no all-zero id', () => {
  for (let index = 0; index < 200; index += 1) {
    const value = createTraceparent();
    const [, traceId, spanId] = value.split('-');

    assert.match(value, FORMAT);
    assert.notEqual(traceId, '0'.repeat(32));
    assert.notEqual(spanId, '0'.repeat(16));
  }
});

test('traceparents are unique', () => {
  const seen = new Set(Array.from({ length: 500 }, () => traceIdOf(createTraceparent())));

  assert.equal(seen.size, 500);
});

test('every request sends a traceparent and a retry keeps its trace id', async () => {
  const client = new CoreRagClient();
  client.retryCount = 1;
  const sent = [];
  const original = globalThis.fetch;
  globalThis.fetch = async (url, options) => {
    sent.push(options.headers.traceparent);
    return new Response('{}', { status: sent.length === 1 ? 500 : 200 });
  };
  try {
    await client.requestJson('http://core.test/a', { method: 'GET' });
    await client.requestJson('http://core.test/b', { method: 'GET' });
  } finally {
    globalThis.fetch = original;
  }

  assert.equal(sent.length, 3);
  sent.forEach((value) => assert.match(value, FORMAT));
  assert.equal(traceIdOf(sent[0]), traceIdOf(sent[1]));
  assert.notEqual(traceIdOf(sent[1]), traceIdOf(sent[2]));
});
