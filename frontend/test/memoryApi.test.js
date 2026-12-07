import assert from 'node:assert/strict';
import { test } from 'node:test';

import { eraseMemory, memoryApi, toggleConsent } from '../src/memoryApi.js';

function recorder(status = 200, body = {}, chatV2 = false) {
  const calls = [];
  const fetchImpl = async (url, options) => {
    calls.push({ url, ...options });
    return new Response(status === 204 ? null : JSON.stringify(body), { status });
  };
  const api = memoryApi({ v1Base: '/v1', v2Base: '/v2', getToken: async () => 'tok', chatV2, fetchImpl });
  return { api, calls };
}

test('getConsent reads the v1 endpoint with the bearer token', async () => {
  const { api, calls } = recorder(200, { enabled: true });
  assert.deepEqual(await api.getConsent(), { enabled: true });
  assert.equal(calls[0].url, '/v1/chat/me/memory-consent');
  assert.equal(calls[0].headers.authorization, 'Bearer tok');
});

test('enabling sends the 365-day retention the API requires', async () => {
  const { api, calls } = recorder();
  await api.setConsent(true);
  assert.equal(calls[0].method, 'PUT');
  assert.deepEqual(JSON.parse(calls[0].body), { enabled: true, retention_days: 365 });
});

test('disabling sends no retention', async () => {
  const { api, calls } = recorder();
  await api.setConsent(false);
  assert.deepEqual(JSON.parse(calls[0].body), { enabled: false });
});

test('list, delete one and erase all hit the v2 item routes', async () => {
  const { api, calls } = recorder(204);
  await api.deleteItem('abc');
  await api.eraseAll();
  assert.deepEqual(calls.map((c) => [c.method, c.url]), [
    ['DELETE', '/v2/me/memory/items/abc'],
    ['DELETE', '/v2/me/memory/items'],
    ['DELETE', '/v2/me/memory/core'],
  ]);
});

test('a failed request throws', async () => {
  const { api } = recorder(500);
  await assert.rejects(api.listItems(), /HTTP 500/);
});

test('turning memory off asks first and does nothing when declined', async () => {
  const sent = [];
  const api = { setConsent: async (v) => sent.push(v) };
  assert.equal(await toggleConsent(api, false, () => false), null);
  assert.deepEqual(sent, []);
  await toggleConsent(api, false, () => true);
  assert.deepEqual(sent, [false]);
});

test('turning memory on needs no confirm', async () => {
  const sent = [];
  const api = { setConsent: async (v) => sent.push(v) };
  await toggleConsent(api, true, () => assert.fail('must not ask'));
  assert.deepEqual(sent, [true]);
});

test('erase only calls the API after confirm', async () => {
  let erased = 0;
  const api = { eraseAll: async () => { erased += 1; } };
  assert.equal(await eraseMemory(api, () => false), false);
  assert.equal(erased, 0);
  assert.equal(await eraseMemory(api, () => true), true);
  assert.equal(erased, 1);
});

test('with chatV2 consent goes through /me/preferences and maps the field', async () => {
  const { api, calls } = recorder(200, { memory_enabled: true }, true);
  assert.equal((await api.getConsent()).enabled, true);
  await api.setConsent(false);
  assert.equal(calls[0].url, '/v2/me/preferences');
  assert.equal(calls[1].method, 'PUT');
  assert.deepEqual(JSON.parse(calls[1].body), { memory_enabled: false });
  await api.setConsent(true);
  assert.deepEqual(JSON.parse(calls[2].body), { memory_enabled: true, retention_days: 365 });
});
