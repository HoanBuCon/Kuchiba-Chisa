import assert from 'node:assert/strict';
import { afterEach, beforeEach, test } from 'node:test';

import { forgotPassword, login, register, resendVerification } from '../src/auth.js';
import { needsGuestHumanCheck, streamTurn } from '../src/chatV2.js';
import { loadTurnstile, turnstileHeaders } from '../src/turnstile.js';

const realFetch = globalThis.fetch;
let calls;

beforeEach(() => {
  calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push({ url, headers: options.headers });
    return new Response(
      JSON.stringify({ access_token: 'a', subject_id: 's', expires_in: 60, account: {} }),
      { status: 200 },
    );
  };
});

afterEach(() => {
  globalThis.fetch = realFetch;
});

const TOKEN = 'widget-token';
const sendAll = (humanToken) => [
  () => login('a@b.c', 'pw', humanToken),
  () => register('a@b.c', 'pw', humanToken),
  () => forgotPassword('a@b.c', humanToken),
  () => resendVerification('a@b.c', humanToken),
];

test('the token header is attached to every guarded auth request', async () => {
  for (const send of sendAll(TOKEN)) await send();

  assert.equal(calls.length, 4);
  for (const call of calls) assert.equal(call.headers['X-Turnstile-Token'], TOKEN);
});

test('no header is sent when there is no token', async () => {
  for (const send of sendAll(undefined)) await send();

  for (const call of calls) assert.equal('X-Turnstile-Token' in call.headers, false);
  assert.deepEqual(turnstileHeaders(''), {});
});

test('a failed human check surfaces as such, not as an unverified e-mail', async () => {
  globalThis.fetch = async () =>
    new Response(JSON.stringify({ detail: 'x' }), {
      status: 403,
      headers: { 'x-error-code': 'human_check_failed' },
    });

  await assert.rejects(login('a@b.c', 'pw'), (error) => error.humanCheck === true);
});

test('a guest needs a token only for the first message and only with a site key', () => {
  const guest = { kind: 'anonymous' };

  assert.equal(needsGuestHumanCheck(guest, null, 'site'), true);
  assert.equal(needsGuestHumanCheck(guest, 'th-1', 'site'), false);
  assert.equal(needsGuestHumanCheck(guest, null, null), false);
  assert.equal(needsGuestHumanCheck({ kind: 'account' }, null, 'site'), false);
});

test('the chat request carries the token header only when given', async () => {
  const headersSeen = [];
  const fetchImpl = async (url, options) => {
    headersSeen.push(options.headers);
    return new Response('no', { status: 500 });
  };

  await assert.rejects(streamTurn({ base: '', accessToken: 't', body: {}, humanToken: TOKEN, fetchImpl }));
  await assert.rejects(streamTurn({ base: '', accessToken: 't', body: {}, fetchImpl }));

  assert.equal(headersSeen[0]['X-Turnstile-Token'], TOKEN);
  assert.equal('X-Turnstile-Token' in headersSeen[1], false);
});

test('a chat human-check rejection is flagged for the UI', async () => {
  const fetchImpl = async () =>
    new Response('{}', { status: 403, headers: { 'x-error-code': 'human_check_failed' } });

  await assert.rejects(
    streamTurn({ base: '', accessToken: 't', body: {}, fetchImpl }),
    (error) => error.humanCheck === true,
  );
});

test('the Turnstile script is injected once and only on demand', async () => {
  const scripts = [];
  const win = {};
  const doc = {
    createElement: () => ({}),
    head: { appendChild: (script) => scripts.push(script) },
  };

  assert.equal(scripts.length, 0);
  const first = loadTurnstile(doc, win);
  const second = loadTurnstile(doc, win);
  assert.equal(scripts.length, 1);
  assert.match(scripts[0].src, /^https:\/\/challenges\.cloudflare\.com\/turnstile\/v0\/api\.js\?render=explicit$/);

  win.turnstile = { render() {} };
  scripts[0].onload();
  assert.equal(await first, win.turnstile);
  assert.equal(await second, win.turnstile);
});
