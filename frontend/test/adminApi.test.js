import assert from 'node:assert/strict';
import { test } from 'node:test';

import { createAdminClient, createOneTimeReveal, requireReason } from '../src/adminApi.js';

const ok = (body, status = 200) => new Response(JSON.stringify(body), { status });
const stepUpRequired = () => ok({ detail: { code: 'step_up_required' } }, 401);

function recorder(...responses) {
  const calls = [];
  const fetchImpl = async (url, init) => {
    calls.push({ url, init });
    const next = responses.shift();
    return typeof next === 'function' ? next() : next;
  };
  return { calls, fetchImpl };
}

const loginOk = () => ok({ csrf_token: 'csrf-1', expires_in: 28800, idle_timeout_seconds: 1800, enrollment_only: false });
const ID = '11111111-1111-1111-1111-111111111111';

test('login keeps the CSRF token and writes send both headers', async () => {
  const { calls, fetchImpl } = recorder(loginOk, () => ok({ account_id: ID, role: 'chia_con', expires_at: null }));
  const client = createAdminClient({ fetchImpl });
  await client.login({ email: 'a@b.c', password: 'pw', code: ' 123456 ' });
  assert.equal(JSON.parse(calls[0].init.body).code, '123456');
  assert.equal(calls[0].init.credentials, 'same-origin');

  await client.grantChiaCon(ID, { reason: ' hỗ trợ ' });
  const write = calls[1].init;
  assert.equal(write.method, 'POST');
  assert.equal(write.headers['X-Admin-CSRF'], 'csrf-1');
  assert.equal(write.headers['X-Chisa-Client'], 'web');
  assert.equal(JSON.parse(write.body).reason, 'hỗ trợ');
});

test('reads do not need write headers', async () => {
  const { calls, fetchImpl } = recorder(loginOk, () => ok({ items: [], next_cursor: null }));
  const client = createAdminClient({ fetchImpl });
  await client.login({ email: 'a@b.c', password: 'pw' });
  await client.listAudit({ action: 'role.grant', actor: '', limit: 50 });
  assert.equal(calls[1].init.headers['X-Admin-CSRF'], undefined);
  assert.match(calls[1].url, /\/audit\?action=role\.grant&limit=50$/);
});

test('reason is required before grant, revoke and export reach the network', async () => {
  const { calls, fetchImpl } = recorder();
  const client = createAdminClient({ fetchImpl });
  assert.throws(() => client.grantChiaCon(ID, { reason: '   ' }), { code: 'reason_required' });
  assert.throws(() => client.revokeChiaCon(ID, { reason: '' }), { code: 'reason_required' });
  await assert.rejects(
    () => client.exportAudit({ since: '2026-01-01T00:00', until: '2026-02-01T00:00', reason: '' }),
    { code: 'reason_required' },
  );
  assert.equal(calls.length, 0);
  assert.throws(() => requireReason('x'.repeat(1001)), { code: 'reason_too_long' });
});

test('step_up_required prompts for a code, verifies it, then retries once', async () => {
  const { calls, fetchImpl } = recorder(loginOk, stepUpRequired, () => ok({ step_up_seconds: 300 }), () => ok({ account_id: ID, revoked: true }));
  const client = createAdminClient({ fetchImpl });
  await client.login({ email: 'a@b.c', password: 'pw', code: '123456' });
  const result = await client.withStepUp(
    () => client.revokeChiaCon('id-1', { reason: 'lạm dụng' }),
    async () => ({ code: '654321', recovery: false }),
  );
  assert.equal(result.revoked, true);
  assert.deepEqual(calls.slice(1).map((c) => c.url.split('/admin')[1]), [
    '/accounts/id-1/roles/chia-con/revoke',
    '/mfa/verify',
    '/accounts/id-1/roles/chia-con/revoke',
  ]);
  assert.equal(calls[2].init.headers['X-Admin-CSRF'], 'csrf-1');
  assert.deepEqual(JSON.parse(calls[2].init.body), { code: '654321' });
});

test('step-up uses the recovery endpoint and a cancelled prompt keeps the error', async () => {
  const { calls, fetchImpl } = recorder(stepUpRequired, () => ok({ step_up_seconds: 300 }), () => ok({ intact: true }), stepUpRequired);
  const client = createAdminClient({ fetchImpl });
  await client.withStepUp(() => client.verifyAudit(), async () => ({ code: 'ABCD-EFGH', recovery: true }));
  assert.match(calls[1].url, /\/mfa\/verify\/recovery$/);
  await assert.rejects(
    () => client.withStepUp(() => client.verifyAudit(), async () => null),
    { code: 'step_up_required' },
  );
});

test('a second step_up_required after the retry is surfaced, not looped', async () => {
  const { calls, fetchImpl } = recorder(stepUpRequired, () => ok({ step_up_seconds: 300 }), stepUpRequired);
  const client = createAdminClient({ fetchImpl });
  await assert.rejects(
    () => client.withStepUp(() => client.verifyAudit(), async () => ({ code: '111111' })),
    { code: 'step_up_required' },
  );
  assert.equal(calls.length, 3);
});

test('errors map to Vietnamese messages and logout clears the CSRF token', async () => {
  const { fetchImpl } = recorder(
    () => ok({ detail: { code: 'mfa_enrollment_required' } }, 403),
    loginOk,
    () => new Response(null, { status: 204 }),
  );
  const client = createAdminClient({ fetchImpl });
  await assert.rejects(() => client.login({ email: 'a@b.c', password: 'pw' }), /xác thực hai bước/);
  assert.equal(client.hasSession(), false);
  await client.login({ email: 'a@b.c', password: 'pw', code: '123456' });
  assert.equal(client.hasSession(), true);
  await client.logout();
  assert.equal(client.hasSession(), false);
});

test('export sends the reason and exposes the chain header', async () => {
  const { calls, fetchImpl } = recorder(
    () => new Response('seq,hash\n', { status: 200, headers: { 'X-Audit-Chain-Intact': 'true' } }),
  );
  const client = createAdminClient({ fetchImpl });
  const file = await client.exportAudit({ since: '2026-01-01T00:00', until: '2026-02-01T00:00', reason: ' kiểm toán ', format: 'jsonl' });
  const params = new URL(calls[0].url, 'http://x').searchParams;
  assert.equal(params.get('reason'), 'kiểm toán');
  assert.equal(params.get('format'), 'jsonl');
  assert.equal(file.chainIntact, 'true');
});

test('recovery codes can be read exactly once', () => {
  const reveal = createOneTimeReveal();
  reveal.store(['AAAA-1111', 'BBBB-2222']);
  assert.deepEqual(reveal.take(), ['AAAA-1111', 'BBBB-2222']);
  assert.equal(reveal.take(), null);
});
